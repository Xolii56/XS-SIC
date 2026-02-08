# src/engine/voice_engine.py
from __future__ import annotations

import json
import queue
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import sounddevice as sd
from vosk import Model, KaldiRecognizer  # type: ignore

from src.engine.executor import execute_action


# -------------------------
# Utils: normalización texto
# -------------------------
_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\sáéíóúüñ]+" , re.IGNORECASE)

def normalize_text(s: str) -> str:
    s = (s or "").strip().lower()
    s = _PUNCT_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s).strip()
    return s


# -------------------------
# Parser números ES (0..100)
# -------------------------
_UNITS = {
    "cero": 0, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
}
_TEENS = {
    "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciseis": 16, "dieciséis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19,
}
_TWENTIES = {
    "veinte": 20, "veintiuno": 21, "veintiuna": 21, "veintidos": 22, "veintidós": 22,
    "veintitres": 23, "veintitrés": 23, "veinticuatro": 24, "veinticinco": 25,
    "veintiseis": 26, "veintiséis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29,
}
_TENS = {
    "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60,
    "setenta": 70, "ochenta": 80, "noventa": 90,
}
_NUM_TOKEN_RE = re.compile(r"^\d{1,3}$")

def parse_number_es_0_100(text: str) -> Optional[int]:
    t = normalize_text(text)
    if not t:
        return None

    if _NUM_TOKEN_RE.match(t):
        v = int(t)
        return v if 0 <= v <= 100 else None

    # exact maps
    if t in _UNITS: return _UNITS[t]
    if t in _TEENS: return _TEENS[t]
    if t in _TWENTIES: return _TWENTIES[t]
    if t in _TENS: return _TENS[t]
    if t in ("cien", "ciento"): return 100

    parts = t.split()

    # "treinta y cinco"
    if len(parts) == 3 and parts[1] == "y":
        ten, unit = parts[0], parts[2]
        if ten in _TENS and unit in _UNITS:
            v = _TENS[ten] + _UNITS[unit]
            return v if 0 <= v <= 100 else None

    return None


# -------------------------
# Templates con {param}
# -------------------------
_PARAM_RE = re.compile(r"\{([a-zA-Z_]\w*)\}")

def template_to_tokens(phrase_raw: str) -> Tuple[bool, List[str], List[str]]:
    """
    Convierte "velocidad {x}" a tokens:
      (has_params=True, param_names=["x"], tokens=["velocidad","{x}"])
    Los literales se normalizan con normalize_text() y se tokenizan por espacios.
    """
    raw = phrase_raw or ""
    matches = list(_PARAM_RE.finditer(raw))
    if not matches:
        # tokens literales
        toks = normalize_text(raw).split()
        return (False, [], toks)

    param_names = [m.group(1) for m in matches]
    tokens: List[str] = []

    last = 0
    for m in matches:
        lit = raw[last:m.start()]
        lit_norm = normalize_text(lit)
        if lit_norm:
            tokens.extend(lit_norm.split())
        tokens.append("{" + m.group(1).lower() + "}")
        last = m.end()

    tail = raw[last:]
    tail_norm = normalize_text(tail)
    if tail_norm:
        tokens.extend(tail_norm.split())

    return (True, [p.lower() for p in param_names], tokens)


@dataclass
class CommandTemplate:
    cmd_id: str
    phrase_raw: str
    action: Dict[str, Any]

    has_params: bool
    param_names: List[str]
    tokens: List[str]


# -------------------------
# Engine State
# -------------------------
@dataclass
class EngineState:
    running: bool = False
    last_error: str = ""


class VoiceEngine:
    def __init__(self, cfg: Dict[str, Any], on_log=None):
        self.cfg = cfg
        self.on_log = on_log or (lambda s: None)
        self.state = EngineState(False, "")

        self._model: Optional[Model] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

        self.templates: List[CommandTemplate] = []
        self.templates_with_params: int = 0
        self.templates_with_x: int = 0

        self.log(f"[Engine] voice_engine file={__file__}")

        self._load_model_from_cfg()
        self._compile_templates()

    def log(self, msg: str) -> None:
        try:
            self.on_log(msg)
        except Exception:
            pass

    def set_config(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self._compile_templates()
        self.log(
            f"[Engine] Config updated. Templates loaded={len(self.templates)} "
            f"templates_with_params={self.templates_with_params} templates_with_x={self.templates_with_x}"
        )

    def start(self) -> None:
        if self.state.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self.state.running = True
        mode = (self.cfg.get("activation", {}) or {}).get("mode", "ptt")
        backend = ((self.cfg.get("output", {}) or {}).get("backend", "keyboard"))
        self.log("[Engine] Started.")
        self.log(f"[Engine] Mode={mode}  backend={backend}")

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self.state.running = False
        self.log("[Engine] Stopped.")

    def _load_model_from_cfg(self) -> None:
        audio = self.cfg.get("audio", {}) or {}
        model_path = str(audio.get("vosk_model_path", "")).strip()
        if not model_path:
            raise ValueError("audio.vosk_model_path vacío")

        self.log("[Engine] Cargando modelo Vosk...")
        self._model = Model(model_path)
        self.log("[Engine] Modelo Vosk cargado.")

    def _compile_templates(self) -> None:
        cmds = self.cfg.get("commands", [])
        if not isinstance(cmds, list):
            cmds = []

        out: List[CommandTemplate] = []
        with_params = 0
        with_x = 0

        phrases_with_braces: List[str] = []

        for c in cmds:
            if not isinstance(c, dict):
                continue
            cid = str(c.get("id", "")).strip()
            phrases = c.get("phrases", [])
            action = c.get("action", {}) or {}
            if not cid or not isinstance(phrases, list):
                continue

            for phr in phrases:
                pr = str(phr)

                if "{" in pr or "}" in pr:
                    phrases_with_braces.append(f"{cid}: {pr}")

                has_params, param_names, tokens = template_to_tokens(pr)
                if has_params:
                    with_params += 1
                    if "x" in param_names:
                        with_x += 1

                out.append(CommandTemplate(
                    cmd_id=cid,
                    phrase_raw=pr,
                    action=action,
                    has_params=has_params,
                    param_names=param_names,
                    tokens=tokens,
                ))

        self.templates = out
        self.templates_with_params = with_params
        self.templates_with_x = with_x

        self.log(f"[Engine] Templates loaded={len(out)} templates_with_params={with_params} templates_with_x={with_x}")
        if phrases_with_braces:
            self.log("[Engine] Phrases with braces detected:")
            for s in phrases_with_braces[:20]:
                self.log(f"  - {s}")

        from_param_count = 0
        for tpl in out:
            if isinstance(tpl.action, dict) and "from_param" in tpl.action:
                from_param_count += 1
        self.log(f"[Engine] Actions with from_param={from_param_count}")

    # -------------------------
    # Matching
    # -------------------------
    def _match_param_tokens_end(self, tpl: CommandTemplate, text_tokens: List[str]) -> Optional[Dict[str, Any]]:
        """
        Matcher robusto: soporta 1 parámetro y que esté al final.
          template: ["velocidad", "{x}"]
          text:     ["velocidad", "cuarenta"]  o ["velocidad","treinta","y","cinco"]
        """
        if not tpl.has_params:
            return None
        if len(tpl.param_names) != 1:
            return None

        pname = tpl.param_names[0]
        placeholder = "{" + pname + "}"

        if placeholder not in tpl.tokens:
            return None

        # Solo soportamos placeholder al final de la plantilla (por ahora)
        if tpl.tokens[-1] != placeholder:
            return None

        prefix = tpl.tokens[:-1]
        if len(text_tokens) <= len(prefix):
            return None

        # prefix exact match
        if text_tokens[:len(prefix)] != prefix:
            return None

        value_tokens = text_tokens[len(prefix):]
        if not value_tokens:
            return None

        value_str = " ".join(value_tokens).strip()
        num = parse_number_es_0_100(value_str)
        if num is None:
            return None

        return {pname: num}

    def _match_command(self, text_final: str) -> Tuple[Optional[CommandTemplate], Dict[str, Any]]:
        tnorm = normalize_text(text_final)
        text_tokens = tnorm.split()

        # 1) Param templates
        for tpl in self.templates:
            if not tpl.has_params:
                continue

            params = self._match_param_tokens_end(tpl, text_tokens)
            if params is not None:
                return tpl, params

        # 2) Exact templates (sin params)
        for tpl in self.templates:
            if tpl.has_params:
                continue
            if text_tokens == tpl.tokens:
                return tpl, {}

        return None, {}

    def _action_with_params(self, action: Dict[str, Any], params: Dict[str, Any]) -> Dict[str, Any]:
        a = dict(action)
        t = str(a.get("type", ""))

        if t == "vjoy_axis":
            mode = str(a.get("mode", "set_percent"))
            if mode == "set_percent" and "from_param" in a:
                pname = str(a.get("from_param", "")).strip().lower()
                if pname and pname in params:
                    v = float(params[pname])

                    rr = a.get("range", {}) or {}
                    mn = float(rr.get("min", 0))
                    mx = float(rr.get("max", 100))
                    if a.get("clamp", True):
                        v = max(mn, min(mx, v))
                    else:
                        if v < mn or v > mx:
                            raise ValueError(f"Param {pname} fuera de rango ({mn}..{mx}): {v}")

                    a["percent"] = v
        return a

    def _input_device(self) -> Optional[int]:
        return (self.cfg.get("audio", {}) or {}).get("input_device", None)

    # -------------------------
    # Audio loop
    # -------------------------
    def _run_loop(self) -> None:
        try:
            assert self._model is not None
            rec = KaldiRecognizer(self._model, 16000)
            rec.SetWords(False)

            act = self.cfg.get("activation", {}) or {}
            mode = str(act.get("mode", "ptt")).lower()

            wake_words = [normalize_text(x) for x in (act.get("wake_words", []) or []) if str(x).strip()]
            wake_cfg = act.get("wake", {}) or {}

            armed_timeout_s = float(wake_cfg.get("armed_timeout_s", 6.0))
            min_listen_after_wake_s = float(wake_cfg.get("min_listen_after_wake_s", 1.2))
            require_speech_after_wake = bool(wake_cfg.get("require_speech_after_wake", True))

            q: "queue.Queue[bytes]" = queue.Queue()

            def callback(indata, frames, time_info, status):
                q.put(bytes(indata))

            dev = self._input_device()

            armed = False
            armed_at = 0.0
            heard_any_speech = False

            with sd.RawInputStream(
                samplerate=16000,
                blocksize=8000,
                dtype="int16",
                channels=1,
                callback=callback,
                device=dev,
            ):
                while not self._stop.is_set():
                    try:
                        data = q.get(timeout=0.2)
                    except queue.Empty:
                        continue

                    if rec.AcceptWaveform(data):
                        res = json.loads(rec.Result() or "{}")
                        txt_raw = res.get("text", "")
                        txt = normalize_text(txt_raw)

                        if not txt:
                            continue

                        self.log(f"[ASR-FINAL] text='{txt}'")

                        if mode == "wake":
                            if not armed:
                                if txt in wake_words:
                                    armed = True
                                    armed_at = time.time()
                                    heard_any_speech = False
                                    self.log(f"[Wake] Wake word detected: '{txt}'")
                                continue

                            heard_any_speech = True

                            tpl, params = self._match_command(txt)
                            self.log(f"[CMD] normalized='{txt}'")
                            if tpl is None:
                                self.log("[CMD] nomatch")
                            else:
                                self.log(f"[CMD] match id='{tpl.cmd_id}' params={params}")
                                try:
                                    runtime_action = self._action_with_params(tpl.action, params)
                                    execute_action(runtime_action, self.cfg)
                                    self.log(f"[EXEC] ok ({tpl.cmd_id})")
                                except Exception as e:
                                    self.state.last_error = str(e)
                                    self.log(f"[EXEC] ERROR ({tpl.cmd_id}): {e}")
                                armed = False
                                continue

                            now = time.time()
                            if now - armed_at < min_listen_after_wake_s:
                                continue
                            if now - armed_at >= armed_timeout_s:
                                if require_speech_after_wake and not heard_any_speech:
                                    self.log("[Wake] Timeout sin comando (no speech).")
                                else:
                                    self.log("[Wake] Timeout sin comando.")
                                armed = False
                                continue

                        else:
                            tpl, params = self._match_command(txt)
                            self.log(f"[CMD] normalized='{txt}'")
                            if tpl is None:
                                self.log("[CMD] nomatch")
                                continue

                            self.log(f"[CMD] match id='{tpl.cmd_id}' params={params}")
                            try:
                                runtime_action = self._action_with_params(tpl.action, params)
                                execute_action(runtime_action, self.cfg)
                                self.log(f"[EXEC] ok ({tpl.cmd_id})")
                            except Exception as e:
                                self.state.last_error = str(e)
                                self.log(f"[EXEC] ERROR ({tpl.cmd_id}): {e}")

                    else:
                        if mode == "wake" and armed:
                            now = time.time()
                            if now - armed_at < min_listen_after_wake_s:
                                continue
                            if now - armed_at >= armed_timeout_s:
                                if require_speech_after_wake and not heard_any_speech:
                                    self.log("[Wake] Timeout sin comando (no speech).")
                                else:
                                    self.log("[Wake] Timeout sin comando.")
                                armed = False
                                continue

        except Exception as e:
            self.state.last_error = str(e)
            self.log(f"[Engine] ERROR: {e}")
        finally:
            self.state.running = False

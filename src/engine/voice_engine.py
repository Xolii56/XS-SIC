# src/engine/voice_engine.py
import json
import queue
import re
import threading
import time
import traceback
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import sounddevice as sd
from vosk import Model, KaldiRecognizer
import keyboard

# ✅ Import nuevo (unificado): keyboard / vJoy / both
from src.engine.executor import execute_action

try:
    import winsound  # type: ignore
    HAS_WINSOUND = True
except Exception:
    HAS_WINSOUND = False

try:
    import pygame  # type: ignore
    HAS_PYGAME = True
except Exception:
    pygame = None
    HAS_PYGAME = False

SAMPLE_RATE = 16000
BLOCKSIZE = 8000


def normalize(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\sáéíóúüñ]", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text)
    return text


def beep(enabled: bool, freq_hz: int, duration_ms: int) -> None:
    if not enabled:
        return
    if HAS_WINSOUND:
        try:
            winsound.Beep(int(freq_hz), int(duration_ms))
        except Exception:
            print("\a", end="", flush=True)
    else:
        print("\a", end="", flush=True)


def tokens(text: str) -> List[str]:
    return [t for t in normalize(text).split(" ") if t]


def match_best_command(text: str, commands: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    tks = tokens(text)
    if not tks:
        return None

    best = None
    best_len = 0

    for cmd in commands:
        phrases = cmd.get("phrases", [])
        if not isinstance(phrases, list):
            continue

        for phr in phrases:
            pt = tokens(phr)
            if not pt:
                continue
            L = len(pt)
            if L < best_len:
                continue

            found = False
            for i in range(0, len(tks) - L + 1):
                if tks[i:i + L] == pt:
                    found = True
                    break

            if found and L >= best_len:
                best = cmd
                best_len = L

    return best


@dataclass
class VoiceEngineState:
    running: bool = False
    last_error: Optional[str] = None


class VoiceEngine:
    def __init__(self, cfg: Dict[str, Any], on_log=None):
        self.cfg = cfg
        self.on_log = on_log

        self.state = VoiceEngineState(False, None)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        self._audio_q: "queue.Queue[bytes]" = queue.Queue()

        self._model_path = ""
        self._model: Optional[Model] = None
        self._rec: Optional[KaldiRecognizer] = None

        # HOT RELOAD
        self._cfg_lock = threading.Lock()
        self._config_version = 0

        self._load_model_from_cfg()

    def _log(self, msg: str) -> None:
        if self.on_log:
            self.on_log(msg)
        else:
            print(msg)

    # ---------- cfg snapshot ----------
    def _snapshot_cfg(self) -> Dict[str, Any]:
        with self._cfg_lock:
            return dict(self.cfg)

    def _activation_mode(self, cfg: Dict[str, Any]) -> str:
        return cfg.get("activation", {}).get("mode", "ptt")

    def _ptt_source(self, cfg: Dict[str, Any]) -> str:
        return cfg.get("activation", {}).get("ptt_source", "keyboard")

    def _ptt_key(self, cfg: Dict[str, Any]) -> str:
        return cfg.get("activation", {}).get("ptt_key", "f9")

    def _ptt_joystick(self, cfg: Dict[str, Any]) -> Dict[str, int]:
        pj = cfg.get("activation", {}).get("ptt_joystick", {}) or {}
        di = int(pj.get("device_index", 0))
        bi = int(pj.get("button_index", 0))
        return {"device_index": di, "button_index": bi}

    def _wake_words(self, cfg: Dict[str, Any]) -> List[str]:
        ww = cfg.get("activation", {}).get("wake_words", [])
        return [normalize(w) for w in ww if isinstance(w, str)]

    def _wake_settings(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        return cfg.get("activation", {}).get("wake", {}) or {}

    def _beep_cfg(self, cfg: Dict[str, Any]) -> Tuple[bool, int, int]:
        fb = cfg.get("feedback", {})
        return (
            bool(fb.get("beep_enabled", True)),
            int(fb.get("beep_freq_hz", 1200)),
            int(fb.get("beep_duration_ms", 120)),
        )

    def _commands(self, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        cmds = cfg.get("commands", [])
        if not isinstance(cmds, list):
            return []
        out = []
        for c in cmds:
            if not isinstance(c, dict):
                continue
            phrases = c.get("phrases", [])
            if not isinstance(phrases, list):
                phrases = []
            c2 = dict(c)
            c2["phrases"] = [normalize(p) for p in phrases if isinstance(p, str)]
            out.append(c2)
        return out

    def _input_device(self, cfg: Dict[str, Any]):
        return cfg.get("audio", {}).get("input_device", None)

    # ---------- vosk ----------
    def _load_model_from_cfg(self) -> None:
        model_path = self.cfg.get("audio", {}).get("vosk_model_path")
        if not isinstance(model_path, str) or not model_path.strip():
            raise ValueError("audio.vosk_model_path no está configurado")
        model_path = model_path.strip()
        if model_path != self._model_path:
            self._log(f"[VOSK] Cargando modelo: {model_path}")
            self._model_path = model_path
            self._model = Model(model_path)
            self._rec = KaldiRecognizer(self._model, SAMPLE_RATE)

    def _reset_recognizer(self) -> None:
        assert self._model is not None
        self._rec = KaldiRecognizer(self._model, SAMPLE_RATE)

    # ---------- audio ----------
    def _audio_callback(self, indata, frames, time_info, status) -> None:
        try:
            self._audio_q.put(bytes(indata))
        except Exception:
            pass

    # ---------- public ----------
    def start(self) -> None:
        if self.state.running:
            return
        self._stop_event.clear()
        self.state.running = True
        self.state.last_error = None
        self._thread = threading.Thread(target=self._run_guarded, daemon=True)
        self._thread.start()
        self._log("[ENGINE] Iniciado")

    def stop(self) -> None:
        if not self.state.running:
            return
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3.0)
        self.state.running = False
        self._log("[ENGINE] Parado")

    def set_config(self, new_cfg: Dict[str, Any]) -> None:
        with self._cfg_lock:
            self.cfg = new_cfg
            self._config_version += 1
        self._load_model_from_cfg()
        self._log(f"[ENGINE] Config aplicada (v{self._config_version})")

    # ---------- robust wrapper ----------
    def _run_guarded(self) -> None:
        retry = 0
        while not self._stop_event.is_set():
            try:
                self._run_loop_once()
                retry = 0
            except Exception:
                retry += 1
                tb = traceback.format_exc()
                self.state.last_error = tb
                self._log("[ENGINE] ERROR FATAL en el motor (no se cierra la UI):")
                self._log(tb)
                wait_s = min(5.0, 0.5 * retry)
                self._log(f"[ENGINE] Reintentando en {wait_s:.1f}s...")
                time.sleep(wait_s)

        self.state.running = False
        self._log("[ENGINE] Loop terminado (stop_event)")

    # ---------- joystick ----------
    def _init_joystick(self, device_index: int):
        if not HAS_PYGAME:
            raise RuntimeError("pygame no está instalado. Instala con: python -m pip install pygame")
        assert pygame is not None

        pygame.init()
        pygame.joystick.init()

        count = pygame.joystick.get_count()
        if count <= 0:
            raise RuntimeError("No se detectan joysticks/HID por pygame.")

        if device_index < 0 or device_index >= count:
            raise RuntimeError(f"Joystick index inválido: {device_index}. Detectados: {count}")

        joy = pygame.joystick.Joystick(device_index)
        joy.init()
        return joy

    # ---------- main loop ----------
    def _run_loop_once(self) -> None:
        self._load_model_from_cfg()
        self._reset_recognizer()
        assert self._rec is not None

        cfg = self._snapshot_cfg()
        local_cfg_ver = self._config_version

        beep_enabled, beep_freq, beep_dur = self._beep_cfg(cfg)
        mode = self._activation_mode(cfg)

        dev = self._input_device(cfg)

        self._log(f"[AUDIO] Input device: {dev if dev is not None else 'default'}")
        self._log(f"[ENGINE] Modo: {mode}")

        # WAKE settings (afinados)
        ws = self._wake_settings(cfg)
        armed_timeout_s = float(ws.get("armed_timeout_s", 6.0))
        silence_to_finalize_s = float(ws.get("silence_to_finalize_s", 1.1))
        min_listen_after_wake_s = float(ws.get("min_listen_after_wake_s", 1.2))
        require_speech_after_wake = bool(ws.get("require_speech_after_wake", True))

        # PTT backend (hot-reloadable)
        ptt_source = self._ptt_source(cfg)
        ptt_key = self._ptt_key(cfg)

        joy = None
        joy_device_index = None
        joy_button_index = None

        def setup_ptt_backend():
            nonlocal ptt_source, ptt_key, joy, joy_device_index, joy_button_index, cfg

            ptt_source = self._ptt_source(cfg)
            ptt_key = self._ptt_key(cfg)

            if mode != "ptt":
                joy = None
                joy_device_index = None
                joy_button_index = None
                return

            if ptt_source == "keyboard":
                joy = None
                joy_device_index = None
                joy_button_index = None
                self._log(f"[PTT] Fuente: keyboard  key={ptt_key}")
            else:
                pj = self._ptt_joystick(cfg)
                joy_device_index = pj["device_index"]
                joy_button_index = pj["button_index"]
                self._log(f"[PTT] Fuente: joystick  device={joy_device_index} button={joy_button_index}")
                joy = self._init_joystick(joy_device_index)
                try:
                    self._log(f"[PTT] Joystick: {joy.get_name()}  (btns={joy.get_numbuttons()})")
                except Exception:
                    self._log("[PTT] Joystick: ?")

        setup_ptt_backend()

        # limpiar cola audio
        while True:
            try:
                self._audio_q.get_nowait()
            except queue.Empty:
                break

        was_ptt_down = False

        # WAKE state
        armed = False
        armed_until = 0.0
        wake_started_at = 0.0
        heard_speech_after_wake = False
        last_partial = ""
        last_partial_change_t = 0.0

        def ptt_is_down() -> bool:
            nonlocal joy
            if ptt_source == "keyboard":
                try:
                    return keyboard.is_pressed(ptt_key)
                except Exception:
                    return False

            if joy is None or joy_button_index is None:
                return False

            assert pygame is not None
            pygame.event.pump()
            try:
                return bool(joy.get_button(int(joy_button_index)))
            except Exception:
                return False

        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            blocksize=BLOCKSIZE,
            dtype="int16",
            channels=1,
            callback=self._audio_callback,
            device=dev
        ):
            while not self._stop_event.is_set():
                # HOT RELOAD
                if local_cfg_ver != self._config_version:
                    cfg = self._snapshot_cfg()
                    local_cfg_ver = self._config_version

                    beep_enabled, beep_freq, beep_dur = self._beep_cfg(cfg)
                    dev = self._input_device(cfg)

                    ws = self._wake_settings(cfg)
                    armed_timeout_s = float(ws.get("armed_timeout_s", 6.0))
                    silence_to_finalize_s = float(ws.get("silence_to_finalize_s", 1.1))
                    min_listen_after_wake_s = float(ws.get("min_listen_after_wake_s", 1.2))
                    require_speech_after_wake = bool(ws.get("require_speech_after_wake", True))

                    try:
                        setup_ptt_backend()
                        self._log(f"[ENGINE] Hot-reload OK (v{local_cfg_ver})")
                    except Exception as e:
                        self._log(f"[ENGINE] Hot-reload ERROR: {e}")

                consumed = False
                while True:
                    try:
                        data = self._audio_q.get_nowait()
                    except queue.Empty:
                        break
                    consumed = True
                    self._rec.AcceptWaveform(data)

                if not consumed:
                    time.sleep(0.01)

                if mode == "ptt":
                    down = ptt_is_down()

                    if down and not was_ptt_down:
                        self._reset_recognizer()
                        was_ptt_down = True
                        continue

                    if (not down) and was_ptt_down:
                        was_ptt_down = False
                        try:
                            result_json = self._rec.FinalResult()
                            text = json.loads(result_json).get("text", "")
                        except Exception:
                            text = ""
                        text = normalize(text)
                        if not text:
                            self._log("[PTT] Sin voz detectada")
                            continue

                        cmd = match_best_command(text, self._commands(cfg))
                        if cmd:
                            beep(beep_enabled, beep_freq, beep_dur)
                            try:
                                execute_action(cmd["action"], cfg)
                                self._log(f"[PTT] OK: {cmd.get('id','?')}  (oído: {text})")
                            except Exception as e:
                                self._log(f"[PTT] ERROR ejecutando {cmd.get('id','?')}: {e}")
                        else:
                            self._log(f"[PTT] Sin comando (oído: {text})")

                else:
                    # ---- WAKE MODE ----
                    try:
                        partial = json.loads(self._rec.PartialResult()).get("partial", "")
                    except Exception:
                        partial = ""
                    partial = normalize(partial)

                    now = time.time()

                    if partial and partial != last_partial:
                        last_partial = partial
                        last_partial_change_t = now
                        if armed:
                            heard_speech_after_wake = True

                    if not armed:
                        if partial and any(w in partial for w in self._wake_words(cfg)):
                            armed = True
                            armed_until = now + armed_timeout_s
                            wake_started_at = now
                            heard_speech_after_wake = False
                            last_partial = ""
                            last_partial_change_t = 0.0

                            self._log("[WAKE] Activado. Di el comando…")
                            self._reset_recognizer()
                            continue
                    else:
                        if now > armed_until:
                            armed = False
                            self._log("[WAKE] Timeout (sin comando).")
                            self._reset_recognizer()
                            continue

                        if (now - wake_started_at) < min_listen_after_wake_s:
                            continue

                        if require_speech_after_wake and (not heard_speech_after_wake):
                            continue

                        if last_partial_change_t and (now - last_partial_change_t) > silence_to_finalize_s:
                            try:
                                final = json.loads(self._rec.FinalResult()).get("text", "")
                            except Exception:
                                final = ""
                            final = normalize(final)

                            if final:
                                cmd = match_best_command(final, self._commands(cfg))
                                if cmd:
                                    beep(beep_enabled, beep_freq, beep_dur)
                                    try:
                                        execute_action(cmd["action"], cfg)
                                        self._log(f"[WAKE] OK: {cmd.get('id','?')}  (oído: {final})")
                                    except Exception as e:
                                        self._log(f"[WAKE] ERROR ejecutando {cmd.get('id','?')}: {e}")
                                else:
                                    self._log(f"[WAKE] Sin comando (oído: {final})")
                            else:
                                self._log("[WAKE] Sin voz detectada (final vacío).")

                            armed = False
                            last_partial = ""
                            last_partial_change_t = 0.0
                            heard_speech_after_wake = False
                            self._reset_recognizer()

# mic_list_discordlike.py
import re
import sounddevice as sd

SUFFIX_RE = re.compile(r"\s*\((WASAPI|MME|WDM-KS|DirectSound|DS)\)\s*$", re.IGNORECASE)

# Palabras que suelen ser "basura" para micro principal
BLOCK_PATTERNS = [
    r"asignador de sonido microsoft",
    r"controlador primario",
    r"mezcla estéreo",
    r"stereo mix",
    r"línea de entrada",
    r"line in",
    r"steam streaming",
    r"waveavercapture",
    r"\bwave\b",
    r"input\s*\(\s*\)",          # Input ()
    r"hands[- ]free",
    r"hf audio",
    r"bluetooth",
]

# Virtuales que a veces se quieren (ponlas en allow si las quieres)
VIRTUAL_PATTERNS = [
    r"virtual microphone",
    r"avermedia",
]

PREFERRED_HINTS = [
    r"micrófono",
    r"microfono",
    r"hyperx",
    r"logitech",
    r"quadcast",
    r"streamcam",
]

def clean_name(name: str) -> str:
    name = name.strip()
    name = SUFFIX_RE.sub("", name).strip()
    return name

def matches_any(text: str, patterns) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in patterns)

def score(name: str) -> int:
    """
    Score alto = mejor candidato.
    """
    t = name.lower()
    s = 0
    if matches_any(t, PREFERRED_HINTS):
        s += 50
    # penaliza cosas raras
    if matches_any(t, VIRTUAL_PATTERNS):
        s -= 10
    if matches_any(t, BLOCK_PATTERNS):
        s -= 100
    return s

def main():
    devs = sd.query_devices()

    candidates = []
    for idx, d in enumerate(devs):
        if int(d.get("max_input_channels", 0)) <= 0:
            continue
        raw_name = str(d.get("name", f"Device {idx}"))
        cn = clean_name(raw_name)

        # filtro duro
        if matches_any(cn, BLOCK_PATTERNS):
            continue

        candidates.append({
            "index": idx,
            "clean": cn,
            "ch": int(d.get("max_input_channels", 0)),
            "sr": int(float(d.get("default_samplerate", 0) or 0)),
            "score": score(cn),
        })

    # agrupar por clean (por si aún quedara duplicado)
    groups = {}
    for c in candidates:
        groups.setdefault(c["clean"].lower(), []).append(c)

    chosen = []
    for _, arr in groups.items():
        # elige el de mayor score, y a igualdad el de más canales
        arr.sort(key=lambda x: (-x["score"], -x["ch"]))
        chosen.append(arr[0])

    chosen.sort(key=lambda x: (-x["score"], x["clean"].lower()))

    print("\n=== LISTA TIPO DISCORD (FILTRADA) ===")
    for i, it in enumerate(chosen, start=1):
        print(f"{i:>2}. {it['clean']}  -> input_device={it['index']}  (ch={it['ch']} {it['sr']}Hz)")

    print("\nSi falta algún micro que sí quieres (AVerMedia/Virtual/etc.), lo activamos con un toggle en la app.")

if __name__ == "__main__":
    main()

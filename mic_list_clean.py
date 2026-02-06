# mic_list_clean.py
import re
import sounddevice as sd

SUFFIX_RE = re.compile(r"\s*\((WASAPI|MME|WDM-KS|DirectSound|DS)\)\s*$", re.IGNORECASE)
PREF_ORDER = ["WASAPI", "DirectSound", "MME", "WDM-KS", "Unknown"]

def clean_name(name: str) -> str:
    name = name.strip()
    name = SUFFIX_RE.sub("", name).strip()
    return name

def detect_api(name: str) -> str:
    m = SUFFIX_RE.search(name)
    return m.group(1) if m else "Unknown"

def api_rank(api: str) -> int:
    try:
        return PREF_ORDER.index(api)
    except ValueError:
        return 999

def main():
    devs = sd.query_devices()

    # recolectar solo inputs
    inputs = []
    for idx, d in enumerate(devs):
        if int(d.get("max_input_channels", 0)) <= 0:
            continue
        name = str(d.get("name", f"Device {idx}"))
        api = detect_api(name)
        cn = clean_name(name)
        inputs.append({
            "index": idx,
            "name": name,
            "clean": cn,
            "api": api,
            "ch": int(d.get("max_input_channels", 0)),
            "sr": int(float(d.get("default_samplerate", 0) or 0))
        })

    # agrupar por nombre limpio
    groups = {}
    for it in inputs:
        key = it["clean"].lower()
        groups.setdefault(key, []).append(it)

    # elegir 1 por grupo, priorizando WASAPI
    chosen = []
    for key, arr in groups.items():
        arr.sort(key=lambda x: (api_rank(x["api"]), -x["ch"]))
        chosen.append(arr[0])

    chosen.sort(key=lambda x: x["clean"].lower())

    print("\n=== LISTA LIMPIA (1 por micro) ===")
    for i, it in enumerate(chosen, start=1):
        print(f"{i:>2}. {it['clean']}  [{it['api']}]  -> input_device={it['index']}  (ch={it['ch']} {it['sr']}Hz)")

    print("\nCopia el 'input_device=XX' al config.json en audio.input_device")
    print("Si quieres probar cuál es cuál, usa mic_probe_clean.py")

if __name__ == "__main__":
    main()

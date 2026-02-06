# mic_probe.py
import time
import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000

def rms_level(data: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(data.astype(np.float32)))))

def main():
    print("Dispositivos de entrada (raw):")
    devs = sd.query_devices()
    for i, d in enumerate(devs):
        if d.get("max_input_channels", 0) > 0:
            print(f"{i:>3} | {d['name']} | ch={d['max_input_channels']} | {int(d['default_samplerate'])}Hz")

    idx = input("\nPon el index del micro a probar: ").strip()
    if not idx:
        return
    device = int(idx)

    print("\nHabla 3 segundos... (mira el nivel)")
    t0 = time.time()

    def callback(indata, frames, time_info, status):
        # indata shape: (frames, channels), float32
        lvl = rms_level(indata[:, 0])
        bar = "#" * min(50, int(lvl * 200))  # escala visual
        print(f"\rLevel: {lvl:.4f} | {bar:<50}", end="", flush=True)

    with sd.InputStream(device=device, channels=1, samplerate=SAMPLE_RATE, dtype="float32", callback=callback):
        while time.time() - t0 < 3.0:
            time.sleep(0.05)

    print("\nHecho.")

if __name__ == "__main__":
    main()

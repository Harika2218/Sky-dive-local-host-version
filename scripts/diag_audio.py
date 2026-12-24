from __future__ import annotations

import numpy as np
import sounddevice as sd

print("Default devices (in, out):", sd.default.device)
for idx in range(len(sd.query_devices())):
    info = sd.query_devices(idx)
    if info["max_input_channels"] <= 0:
        continue
    if info["hostapi"] != 0:  # MME only for clean test
        continue
    try:
        s = sd.InputStream(device=idx, samplerate=16000, channels=1, dtype="int16", blocksize=960)
        s.start()
        data, ov = s.read(16000)  # 1 second
        s.stop()
        s.close()
        max_abs = int(np.max(np.abs(data)))
        rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
        print(f"IN [{idx}] {info['name']}: max_abs={max_abs} rms={rms:.2f} overflow={ov}")
    except Exception as exc:
        print(f"IN [{idx}] {info['name']}: ERROR {exc}")

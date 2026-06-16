import soundcard as sc
import numpy as np

mics = sc.all_microphones(include_loopback=True)
for idx, m in enumerate(mics):
    prefix = "[Loopback] " if m.isloopback else "[Input] "
    print(f"[{idx}] {prefix}{m.name}")

# Test capture from the VAC loopback (index 3 based on logs)
print("\nTesting capture from loopback device index 3...")
mic = mics[3]
print(f"Device: {mic.name}, isLoopback: {mic.isloopback}")

try:
    with mic.recorder(samplerate=48000, blocksize=1024) as recorder:
        for i in range(5):
            data = recorder.record(numframes=1024)
            print(f"Block {i}: shape={data.shape}, channels={data.shape[1]}, max={np.max(np.abs(data)):.6f}")
            if data.shape[1] >= 6:
                for ch in range(data.shape[1]):
                    peak = np.max(np.abs(data[:, ch]))
                    print(f"  Channel {ch}: peak={peak:.6f}")
except Exception as e:
    print(f"Error: {e}")

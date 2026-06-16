import numpy as np
import time

def resample_block(data, fs_in, fs_out):
    if fs_in == fs_out:
        return data
    num_samples_in = data.shape[0]
    num_samples_out = int(round(num_samples_in * fs_out / fs_in))
    indices = np.linspace(0, num_samples_in - 1, num_samples_out)
    resampled_data = np.zeros((num_samples_out, data.shape[1]), dtype=data.dtype)
    x_in = np.arange(num_samples_in)
    for ch in range(data.shape[1]):
        resampled_data[:, ch] = np.interp(indices, x_in, data[:, ch])
    return resampled_data

# Create a dummy block: 10ms of stereo audio at 48000 Hz (480 frames, 2 channels)
data = np.random.uniform(-1.0, 1.0, (480, 2)).astype(np.float32)

t0 = time.perf_counter()
n_runs = 10000
for _ in range(n_runs):
    _ = resample_block(data, 48000, 96000)
t1 = time.perf_counter()

avg_time_ms = (t1 - t0) * 1000 / n_runs
print(f"Average resampling time: {avg_time_ms:.4f} ms per block")
print(f"This is {avg_time_ms * 100 / 10.0:.2f}% of the 10ms block duration.")

import sounddevice as sd
import numpy as np
import time

fs = 48000
duration = 2.0
t = np.linspace(0, duration, int(fs * duration), endpoint=False)
tone = 0.2 * np.sin(2 * np.pi * 440 * t)
tone_stereo = np.column_stack((tone, tone))

# We will try to play on index 18 (Speakers Realtek WASAPI) and 17 (Headphones Realtek WASAPI)
try:
    print("Opening Speakers (WASAPI) at index 18...")
    s1 = sd.OutputStream(device=18, samplerate=fs, blocksize=1024, channels=2, latency='low')
    print("Opening Headphones (WASAPI) at index 17...")
    s2 = sd.OutputStream(device=17, samplerate=fs, blocksize=1024, channels=2, latency='low')
    
    s1.start()
    s2.start()
    print("Streams started successfully!")
    time.sleep(1.0)
    s1.stop(); s1.close()
    s2.stop(); s2.close()
    print("Streams closed successfully!")
except Exception as e:
    print(f"Error: {e}")

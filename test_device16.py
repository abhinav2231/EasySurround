import sounddevice as sd

device = 16
name = sd.query_devices(device)['name']
max_ch = sd.query_devices(device)['max_output_channels']
default_sr = sd.query_devices(device)['default_samplerate']

print(f"Device {device}: {name}")
print(f"Max Outputs: {max_ch}")
print(f"Default Sample Rate: {default_sr}")

for rate in [44100, 48000, 96000]:
    for channels in [2, 6, 8]:
        try:
            print(f"Checking rate={rate}, channels={channels}...")
            sd.check_output_settings(device=device, samplerate=rate, channels=channels)
            print(f"  -> SUCCESS (check settings)")
            
            stream = sd.OutputStream(device=device, samplerate=rate, channels=channels, blocksize=480, latency='low')
            stream.start()
            stream.stop()
            stream.close()
            print(f"  -> SUCCESS (open & start stream)")
        except Exception as e:
            print(f"  -> FAILED: {e}")

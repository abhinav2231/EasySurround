import sounddevice as sd

for rate in [44100, 48000, 96000]:
    for device in [16, 17]:
        try:
            name = sd.query_devices(device)['name']
            print(f"Checking device {device} ({name}) at sample rate {rate}...")
            # Try to check output settings
            sd.check_output_settings(device=device, samplerate=rate, channels=2)
            print(f"  -> SUCCESS (check settings)")
            
            # Actually try to open it to be absolutely sure
            stream = sd.OutputStream(device=device, samplerate=rate, channels=2, latency='low')
            stream.start()
            stream.stop()
            stream.close()
            print(f"  -> SUCCESS (open & start stream)")
        except Exception as e:
            print(f"  -> FAILED: {e}")

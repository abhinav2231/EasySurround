import sounddevice as sd
for i, d in enumerate(sd.query_devices()):
    print(f"{i}: {d['name']} (API: {sd.query_hostapis(d['hostapi'])['name']}, OutCh: {d['max_output_channels']}, InCh: {d['max_input_channels']})")

import sounddevice as sd
import sys

print("Python version:", sys.version)
print("\n--- sounddevice version:", sd.__version__, "---")

devices = sd.query_devices()
for idx, dev in enumerate(devices):
    try:
        hostapi = sd.query_hostapis(dev['hostapi'])['name']
        print(f"Device {idx}: {dev['name']}")
        print(f"  HostAPI: {hostapi}")
        print(f"  Max Inputs: {dev['max_input_channels']}, Max Outputs: {dev['max_output_channels']}")
        print(f"  Default SampleRate: {dev['default_samplerate']}")
    except Exception as e:
        print(f"  Error querying: {e}")

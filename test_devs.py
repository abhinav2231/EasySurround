import comtypes
from pycaw.pycaw import AudioUtilities, IMMDeviceEnumerator, EDataFlow, DEVICE_STATE
from pycaw.constants import CLSID_MMDeviceEnumerator
import soundcard as sc

def get_active_inputs():
    comtypes.CoInitialize()
    active_names = []
    try:
        device_enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator,
            IMMDeviceEnumerator,
            comtypes.CLSCTX_INPROC_SERVER
        )
        collection = device_enumerator.EnumAudioEndpoints(EDataFlow.eCapture.value, DEVICE_STATE.ACTIVE.value)
        count = collection.GetCount()
        for i in range(count):
            dev = collection.Item(i)
            if dev is not None:
                audio_device = AudioUtilities.CreateDevice(dev)
                active_names.append(audio_device.FriendlyName)
    except Exception as e:
        print(f"Error: {e}")
    finally:
        comtypes.CoUninitialize()
    return active_names

print("--- Active Input Devices (via Pycaw) ---")
for name in get_active_inputs():
    print(name)

print("\n--- Soundcard Microphones ---")
for idx, m in enumerate(sc.all_microphones(include_loopback=True)):
    print(f"{idx}: {m.name} (Loopback: {m.isloopback})")

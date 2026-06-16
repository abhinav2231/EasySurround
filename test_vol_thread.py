import threading
import comtypes
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
from ctypes import cast, POINTER
from comtypes import CLSCTX_ALL

def test_endpoint_volume():
    comtypes.CoInitialize()
    try:
        devs = AudioUtilities.GetSpeakers()
        print(f"Type: {type(devs)}")
        print(f"Has EndpointVolume: {hasattr(devs, 'EndpointVolume')}")
        
        # Method 1: Use AudioDevice.EndpointVolume property
        try:
            vol = devs.EndpointVolume
            print(f"Method1 EndpointVolume: {vol.GetMasterVolumeLevelScalar()}")
        except Exception as e:
            print(f"Method1 failed: {e}")
        
        # Method 2: Use _dev.Activate
        try:
            iface = devs._dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            vol2 = cast(iface, POINTER(IAudioEndpointVolume))
            print(f"Method2 _dev.Activate: {vol2.GetMasterVolumeLevelScalar()}")
        except Exception as e:
            print(f"Method2 failed: {e}")
    finally:
        comtypes.CoUninitialize()

t = threading.Thread(target=test_endpoint_volume)
t.start()
t.join()
print("Done")

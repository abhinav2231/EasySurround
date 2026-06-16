import comtypes
from ctypes import c_wchar_p, c_uint
from pycaw.pycaw import AudioUtilities
from pycaw.constants import EDataFlow

comtypes.CoInitialize()

CLSID_PolicyConfigClient = comtypes.GUID("{870AF99C-171D-4F9E-AF0D-E63Df40c2BC9}")
IID_IPolicyConfig = comtypes.GUID("{F8679F50-850A-41CE-981A-2609A0DF7F4B}")

class IPolicyConfig(comtypes.IUnknown):
    _iid_ = IID_IPolicyConfig
    _methods_ = [
        comtypes.STDMETHOD(comtypes.HRESULT, 'GetMixFormat', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'GetDeviceFormat', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'ResetDeviceFormat', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'SetDeviceFormat', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'GetProcessingPeriod', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'SetProcessingPeriod', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'GetShareMode', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'SetShareMode', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'GetPropertyValue', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'SetPropertyValue', []),
        comtypes.STDMETHOD(comtypes.HRESULT, 'SetDefaultEndpoint', 
                           [c_wchar_p, c_uint]),
        comtypes.STDMETHOD(comtypes.HRESULT, 'SetEndpointVisibility', [])
    ]

def get_default():
    devices = AudioUtilities.GetSpeakers()
    return devices.id

def set_default(device_id):
    policy_config = comtypes.CoCreateInstance(
        CLSID_PolicyConfigClient, 
        IPolicyConfig, 
        comtypes.CLSCTX_ALL
    )
    policy_config.SetDefaultEndpoint(device_id, 0)
    policy_config.SetDefaultEndpoint(device_id, 1)
    policy_config.SetDefaultEndpoint(device_id, 2)

try:
    print("Default device is:", get_default())
    # Set it back to itself just to test if IPolicyConfig works
    set_default(get_default())
    print("Success setting default device!")
except Exception as e:
    print(f"Error: {e}")

comtypes.CoUninitialize()

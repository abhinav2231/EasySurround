import asyncio
# pyrefly: ignore [missing-import]
import websockets
import json
import sounddevice as sd
import soundcard as sc
from ctypes import cast, POINTER
from comtypes import CLSCTX_ALL
import numpy as np
import threading
import queue
import time
import subprocess
import os
import sys
import logging
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
import scipy.signal as signal

# Setup logging to %TEMP%\easysurround.log
log_file = os.path.join(os.environ.get('TEMP', '.'), 'easysurround.log')
logging.basicConfig(
    filename=log_file,
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    filemode='w'
)
logger = logging.getLogger('EasySurround')

def log(msg):
    print(msg)
    logger.info(msg)

log("Backend starting...")

# Set High Priority
try:
    import psutil
    p = psutil.Process(os.getpid())
    p.nice(psutil.HIGH_PRIORITY_CLASS)
    log("Set process priority to HIGH")
except Exception as e:
    log(f"Failed to set priority: {e}")

def get_resource_path(filename):
    if getattr(sys, 'frozen', False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, filename)

NIRCMD_PATH = get_resource_path("nircmd.exe")

# Global state
routing_active = False
streams = []
sc_mics = []
capture_thread = None
vol_thread = None
original_default_device = None
original_default_device_id = None
last_data_timestamp = 0
last_start_params = None
last_multichannel_time = 0.0
is_multichannel = False
selected_front_device = None
selected_rear_device = None
selected_center_device = None
selected_input_device = None
routing_mode = "2-device"
upmix_mode = "mirror"
sync_test_active = False
is_loopback_input = True
original_front_volume = None
original_center_volume = None
original_rear_volume = None

# Audio parameters
app_master_volume = 0.8
system_volume_scalar = 1.0
vol_fl = vol_fr = vol_c = vol_lfe = vol_rl = vol_rr = 1.0
current_audio_format = "Waiting for stream..."
current_peaks = [0.0] * 8
front_delay_ms = 0
center_delay_ms = 0
rear_delay_ms = 0

# Crossover & Bass Management parameters
crossover_enabled = False
crossover_frequency = 80.0

crossover_b_hp = None
crossover_a_hp = None
crossover_b_lp = None
crossover_a_lp = None

def update_crossover_coefficients(freq):
    global crossover_b_hp, crossover_a_hp, crossover_b_lp, crossover_a_lp, crossover_frequency
    crossover_frequency = freq
    try:
        # HPF crossover for channel speakers is fixed at 80 Hz
        b_hp, a_hp = signal.butter(2, 80.0, btype='high', fs=48000)
        # LPF crossover for subwoofer/LFE is fixed at 120 Hz
        b_lp, a_lp = signal.butter(2, 120.0, btype='low', fs=48000)
        crossover_b_hp, crossover_a_hp = b_hp, a_hp
        crossover_b_lp, crossover_a_lp = b_lp, a_lp
    except Exception as e:
        log(f"Error calculating crossover coefficients: {e}")

# Initial calculation
update_crossover_coefficients(80.0)

class LocalCrossover:
    def __init__(self, num_channels=2):
        self.num_channels = num_channels
        self.b_hp = crossover_b_hp
        self.a_hp = crossover_a_hp
        self.b_lp = crossover_b_lp
        self.a_lp = crossover_a_lp
        
        # Initialize state vectors
        zi_hp = signal.lfilter_zi(self.b_hp, self.a_hp)
        self.zi_hp = np.tile(zi_hp[:, np.newaxis], (1, self.num_channels))
        
        zi_lp = signal.lfilter_zi(self.b_lp, self.a_lp)
        self.zi_lp = np.tile(zi_lp[:, np.newaxis], (1, self.num_channels))
        
    def update_coeffs(self):
        if self.b_hp is not crossover_b_hp:
            self.b_hp = crossover_b_hp
            self.a_hp = crossover_a_hp
            self.b_lp = crossover_b_lp
            self.a_lp = crossover_a_lp
            
    def high_pass(self, data):
        # data shape: (frames, channels)
        is_1d = data.ndim == 1
        if is_1d:
            data = data[:, np.newaxis]
        if data.shape[1] != self.num_channels:
            self.num_channels = data.shape[1]
            zi_hp = signal.lfilter_zi(self.b_hp, self.a_hp)
            self.zi_hp = np.tile(zi_hp[:, np.newaxis], (1, self.num_channels))
        filtered, self.zi_hp = signal.lfilter(self.b_hp, self.a_hp, data, zi=self.zi_hp, axis=0)
        if is_1d:
            return filtered[:, 0]
        return filtered

    def low_pass(self, data):
        # data shape: (frames, channels)
        is_1d = data.ndim == 1
        if is_1d:
            data = data[:, np.newaxis]
        if data.shape[1] != self.num_channels:
            self.num_channels = data.shape[1]
            zi_lp = signal.lfilter_zi(self.b_lp, self.a_lp)
            self.zi_lp = np.tile(zi_lp[:, np.newaxis], (1, self.num_channels))
        filtered, self.zi_lp = signal.lfilter(self.b_lp, self.a_lp, data, zi=self.zi_lp, axis=0)
        if is_1d:
            return filtered[:, 0]
        return filtered

# Global Queues and Delay Line Class
front_queue = queue.Queue(maxsize=4)
center_queue = queue.Queue(maxsize=4)
rear_queue = queue.Queue(maxsize=4)
current_input_channels = 2

class DelayLine:
    def __init__(self, samplerate=48000, channels=2, max_delay_ms=200):
        self.samplerate = samplerate
        self.channels = channels
        self.max_samples = int(max_delay_ms * samplerate / 1000.0) + 48000
        self.buffer = np.zeros((self.max_samples, channels), dtype=np.float32)
        self.write_ptr = 0
        self.delay_samples = 0
        
    def set_delay(self, delay_ms):
        self.delay_samples = min(int(delay_ms * self.samplerate / 1000.0), self.max_samples - 48000)
        
    def process(self, input_data):
        frames = input_data.shape[0]
        if input_data.shape[1] != self.channels:
            temp = np.zeros((frames, self.channels), dtype=np.float32)
            temp[:, :min(input_data.shape[1], self.channels)] = input_data[:, :min(input_data.shape[1], self.channels)]
            input_data = temp
            
        # Write to buffer
        end_ptr = self.write_ptr + frames
        if end_ptr <= self.max_samples:
            self.buffer[self.write_ptr:end_ptr] = input_data
        else:
            part1 = self.max_samples - self.write_ptr
            part2 = frames - part1
            self.buffer[self.write_ptr:] = input_data[:part1]
            self.buffer[:part2] = input_data[part1:]
            
        # Read from buffer at (write_ptr - delay_samples)
        read_ptr = (self.write_ptr - self.delay_samples) % self.max_samples
        out_data = np.zeros((frames, self.channels), dtype=np.float32)
        end_read = read_ptr + frames
        if end_read <= self.max_samples:
            out_data[:] = self.buffer[read_ptr:end_read]
        else:
            part1 = self.max_samples - read_ptr
            part2 = frames - part1
            out_data[:part1] = self.buffer[read_ptr:]
            out_data[part1:] = self.buffer[:part2]
            
        self.write_ptr = (self.write_ptr + frames) % self.max_samples
        return out_data
def soft_clip(x):
    abs_x = np.abs(x)
    mask = abs_x > 0.85
    if np.any(mask):
        out = np.copy(x)
        out[mask] = np.sign(x[mask]) * (0.85 + 0.15 * np.tanh((abs_x[mask] - 0.85) / 0.15))
        return out
    return x

def extract_surround_from_stereo(fl, fr, center=None, base=1.0):
    """Extract surround/ambient signal from front channels using matrix decoding.
    
    Uses L-R difference to mathematically cancel centered (in-phase) dialogue.
    Aggressively subtracts Center channel to eliminate dialogue bleed.
    Delivers 100% pure separate rear surround without front leakage.
    """
    raw_diff = fl - fr
    
    # If center channel (dialogue) is active, subtract it aggressively to cancel dialogue bleed
    if center is not None and np.max(np.abs(center)) > 0.001:
        fl_clean = fl - center * 0.8
        fr_clean = fr - center * 0.8
        clean_diff = fl_clean - fr_clean
        surround = clean_diff * base
    else:
        surround = raw_diff * base
    
    # Pure spacious out-of-phase surround without front channel leakage
    rl = np.clip(surround * 1.0, -1.0, 1.0)
    rr = np.clip(-surround * 1.0, -1.0, 1.0)
    
    return rl, rr

def get_test_noise_block(start_idx, frames):
    block = np.zeros((frames, 2), dtype=np.float32)
    fs = 48000
    period = 48000
    beep_len = 2400  # 50ms at 48kHz
    
    g_indices = np.arange(start_idx, start_idx + frames)
    phases = g_indices % period
    
    mask = phases < beep_len
    if np.any(mask):
        p = phases[mask]
        t = p / fs
        tone = np.sin(2.0 * np.pi * 1000.0 * t)
        
        fade = np.ones_like(p, dtype=np.float32)
        
        # 5ms fade-in
        in_mask = p < 240
        fade[in_mask] = p[in_mask] / 240.0
        
        # 15ms fade-out
        out_mask = p > (beep_len - 720)
        fade[out_mask] = (beep_len - p[out_mask]) / 720.0
        
        noise = np.random.uniform(-0.15, 0.15, size=len(p))
        sig = (tone * 0.85 + noise * 0.15) * fade * 0.5
        block[mask, 0] = sig
        block[mask, 1] = sig
        
    return block

def get_volume_interface_by_name(device_name):
    if not device_name:
        return None
    import comtypes
    from pycaw.pycaw import AudioUtilities, IMMDeviceEnumerator, EDataFlow, DEVICE_STATE
    from pycaw.constants import CLSID_MMDeviceEnumerator
    try:
        device_enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator,
            IMMDeviceEnumerator,
            comtypes.CLSCTX_ALL
        )
        collection = device_enumerator.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
        target_name_clean = device_name.lower().strip()
        
        # Remove hostapi suffix if present in device_name
        for suffix in [" (windows wasapi)", " (mme)"]:
            if target_name_clean.endswith(suffix):
                target_name_clean = target_name_clean[:-len(suffix)].strip()
                
        # Extract name if it contains '|' prefix
        if '|' in target_name_clean:
            target_name_clean = target_name_clean.split('|', 1)[1].strip()
            
        if target_name_clean.startswith("[loopback] "):
            target_name_clean = target_name_clean[len("[loopback] "):].strip()
        elif target_name_clean.startswith("[input] "):
            target_name_clean = target_name_clean[len("[input] "):].strip()
            
        for i in range(collection.GetCount()):
            dev = collection.Item(i)
            device = AudioUtilities.CreateDevice(dev)
            friendly_name = device.FriendlyName.lower().strip()
            
            if target_name_clean in friendly_name or friendly_name in target_name_clean:
                try:
                    return device.EndpointVolume
                except Exception as e:
                    log(f"Failed to get volume interface for '{device.FriendlyName}': {e}")
    except Exception as e:
        log(f"Error finding volume interface for '{device_name}': {e}")
    return None

def find_render_device_id_by_name(device_name):
    if not device_name:
        return None
    import comtypes
    from pycaw.pycaw import AudioUtilities, IMMDeviceEnumerator, EDataFlow, DEVICE_STATE
    from pycaw.constants import CLSID_MMDeviceEnumerator
    try:
        device_enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator,
            IMMDeviceEnumerator,
            comtypes.CLSCTX_ALL
        )
        collection = device_enumerator.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
        target_name_clean = device_name.lower().strip()
        
        for suffix in [" (windows wasapi)", " (mme)"]:
            if target_name_clean.endswith(suffix):
                target_name_clean = target_name_clean[:-len(suffix)].strip()
                
        if '|' in target_name_clean:
            target_name_clean = target_name_clean.split('|', 1)[1].strip()
            
        if target_name_clean.startswith("[loopback] "):
            target_name_clean = target_name_clean[len("[loopback] "):].strip()
        elif target_name_clean.startswith("[input] "):
            target_name_clean = target_name_clean[len("[input] "):].strip()
            
        for i in range(collection.GetCount()):
            dev = collection.Item(i)
            device = AudioUtilities.CreateDevice(dev)
            friendly_name = device.FriendlyName.lower().strip()
            if target_name_clean in friendly_name or friendly_name in target_name_clean:
                return dev.GetId()
    except Exception as e:
        log(f"Error finding device ID for '{device_name}': {e}")
    return None

def volume_poll_thread():
    global system_volume_scalar, app_master_volume, routing_active, selected_input_device, selected_front_device, selected_rear_device, selected_center_device, routing_mode
    time.sleep(1.0)
    import comtypes
    comtypes.CoInitialize()
    try:
        # Determine the name of the VAC / Input device to bind to
        input_parts = str(selected_input_device).split('|', 1)
        input_name = input_parts[1] if len(input_parts) == 2 else selected_input_device
        vac_name = input_name
        if vac_name.startswith("[Loopback] "):
            vac_name = vac_name[len("[Loopback] "):]
        elif vac_name.startswith("[Input] "):
            vac_name = vac_name[len("[Input] "):]

        log(f"Volume poll thread attempting to bind to VAC device: {vac_name}")
        vac_volume_iface = get_volume_interface_by_name(vac_name)
        
        # Get physical speaker interfaces
        front_name = selected_front_device.split('|', 1)[1] if '|' in str(selected_front_device) else selected_front_device
        rear_name = selected_rear_device.split('|', 1)[1] if '|' in str(selected_rear_device) else selected_rear_device
        center_name = selected_center_device.split('|', 1)[1] if (selected_center_device and '|' in str(selected_center_device)) else selected_center_device
        
        front_volume_iface = get_volume_interface_by_name(front_name)
        rear_volume_iface = get_volume_interface_by_name(rear_name)
        center_volume_iface = get_volume_interface_by_name(center_name) if (routing_mode == "3-device" and center_name) else None
        
        # If VAC interface is not found, fallback to default speakers
        if not vac_volume_iface:
            speakers = AudioUtilities.GetSpeakers()
            if speakers:
                vac_volume_iface = speakers.EndpointVolume
                log(f"Volume poll thread fallback: bound to default speakers volume interface")
                
        # Initialize last known volumes
        last_vac_vol = vac_volume_iface.GetMasterVolumeLevelScalar() if vac_volume_iface else 1.0
        last_front_vol = front_volume_iface.GetMasterVolumeLevelScalar() if front_volume_iface else 1.0
        last_rear_vol = rear_volume_iface.GetMasterVolumeLevelScalar() if rear_volume_iface else 1.0
        last_center_vol = center_volume_iface.GetMasterVolumeLevelScalar() if center_volume_iface else 1.0
        last_app_master = app_master_volume
        
        # Initial synchronization: set physical speakers to match (VAC volume * App Master Volume)
        target_vol = last_vac_vol * last_app_master
        if front_volume_iface:
            try:
                front_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                last_front_vol = target_vol
            except Exception as e:
                log(f"Failed to set initial front volume: {e}")
        if center_volume_iface:
            try:
                center_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                last_center_vol = target_vol
            except Exception as e:
                log(f"Failed to set initial center volume: {e}")
        if rear_volume_iface and selected_front_device != selected_rear_device:
            try:
                rear_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                last_rear_vol = target_vol
            except Exception as e:
                log(f"Failed to set initial rear volume: {e}")
                
        system_volume_scalar = last_vac_vol
        
        while routing_active:
            try:
                # 1. Read current levels
                cur_vac_vol = vac_volume_iface.GetMasterVolumeLevelScalar() if vac_volume_iface else 1.0
                cur_vac_mute = vac_volume_iface.GetMute() if vac_volume_iface else False
                
                cur_front_vol = front_volume_iface.GetMasterVolumeLevelScalar() if front_volume_iface else 1.0
                cur_front_mute = front_volume_iface.GetMute() if front_volume_iface else False
                
                cur_app_master = app_master_volume
                
                # We prioritize changes in this order:
                # A. If the user changed the Master Volume slider in our app:
                if abs(cur_app_master - last_app_master) > 0.005:
                    target_vol = cur_vac_vol * cur_app_master
                    log(f"App master volume slider changed to {cur_app_master:.2f}. Syncing physical speakers to {target_vol:.2f}")
                    if front_volume_iface:
                        try: front_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                        except: pass
                        last_front_vol = target_vol
                    if center_volume_iface:
                        try: center_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                        except: pass
                        last_center_vol = target_vol
                    if rear_volume_iface and selected_front_device != selected_rear_device:
                        try: rear_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                        except: pass
                        last_rear_vol = target_vol
                    last_app_master = cur_app_master
                    system_volume_scalar = cur_vac_vol
                    
                # B. If the user changed the Windows default volume (VAC volume):
                elif abs(cur_vac_vol - last_vac_vol) > 0.005:
                    target_vol = cur_vac_vol * cur_app_master
                    log(f"Windows system volume (VAC) changed to {cur_vac_vol:.2f}. Syncing physical speakers to {target_vol:.2f}")
                    if front_volume_iface:
                        try: front_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                        except: pass
                        last_front_vol = target_vol
                    if center_volume_iface:
                        try: center_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                        except: pass
                        last_center_vol = target_vol
                    if rear_volume_iface and selected_front_device != selected_rear_device:
                        try: rear_volume_iface.SetMasterVolumeLevelScalar(target_vol, None)
                        except: pass
                        last_rear_vol = target_vol
                    last_vac_vol = cur_vac_vol
                    system_volume_scalar = cur_vac_vol
                    
                # C. If the user changed the physical front speaker volume directly:
                elif front_volume_iface and abs(cur_front_vol - last_front_vol) > 0.005:
                    # Calculate new system_volume_scalar based on physical volume and app_master_volume
                    # since physical_vol = system_volume_scalar * app_master_volume
                    if cur_app_master > 0.01:
                        new_vac_vol = min(1.0, cur_front_vol / cur_app_master)
                    else:
                        new_vac_vol = cur_front_vol
                        
                    log(f"Physical front volume changed to {cur_front_vol:.2f}. Syncing default volume to {new_vac_vol:.2f}")
                    if vac_volume_iface:
                        try: vac_volume_iface.SetMasterVolumeLevelScalar(new_vac_vol, None)
                        except: pass
                        last_vac_vol = new_vac_vol
                    if center_volume_iface:
                        try: center_volume_iface.SetMasterVolumeLevelScalar(cur_front_vol, None)
                        except: pass
                        last_center_vol = cur_front_vol
                    if rear_volume_iface and selected_front_device != selected_rear_device:
                        try: rear_volume_iface.SetMasterVolumeLevelScalar(cur_front_vol, None)
                        except: pass
                        last_rear_vol = cur_front_vol
                    last_front_vol = cur_front_vol
                    system_volume_scalar = new_vac_vol
                    
                # D. Keep rear and center volumes in sync with front volume in case they drift
                elif front_volume_iface:
                    if center_volume_iface:
                        cur_center_vol = center_volume_iface.GetMasterVolumeLevelScalar()
                        if abs(cur_front_vol - cur_center_vol) > 0.01:
                            try: center_volume_iface.SetMasterVolumeLevelScalar(cur_front_vol, None)
                            except: pass
                            last_center_vol = cur_front_vol
                    if rear_volume_iface and selected_front_device != selected_rear_device:
                        cur_rear_vol = rear_volume_iface.GetMasterVolumeLevelScalar()
                        if abs(cur_front_vol - cur_rear_vol) > 0.01:
                            try: rear_volume_iface.SetMasterVolumeLevelScalar(cur_front_vol, None)
                            except: pass
                            last_rear_vol = cur_front_vol
                            
                # Sync Mute status
                if vac_volume_iface:
                    mute_state = cur_vac_mute
                    if front_volume_iface and front_volume_iface.GetMute() != mute_state:
                        try: front_volume_iface.SetMute(mute_state, None)
                        except: pass
                    if center_volume_iface and center_volume_iface.GetMute() != mute_state:
                        try: center_volume_iface.SetMute(mute_state, None)
                        except: pass
                    if rear_volume_iface and rear_volume_iface.GetMute() != mute_state:
                        try: rear_volume_iface.SetMute(mute_state, None)
                        except: pass
                        
            except Exception as e:
                pass
            time.sleep(0.1)
    finally:
        comtypes.CoUninitialize()

def refresh_sounddevice():
    try:
        sd._terminate()
        sd._initialize()
        log("Re-initialized PortAudio successfully.")
    except Exception as e:
        log(f"Failed to re-initialize PortAudio: {e}")

def resolve_output_device(name_or_id):
    if name_or_id is None:
        return None
    
    parts = str(name_or_id).split('|', 1)
    target_idx = None
    target_name = name_or_id
    if len(parts) == 2:
        try:
            target_idx = int(parts[0])
            target_name = parts[1]
        except ValueError:
            pass

    devices = sd.query_devices()
    
    # Helper to check match
    def get_full_dev_name(dev, hostapi):
        return f"{dev['name']} ({hostapi})"
    
    # 1. Try index-based lookup and verify device name matches
    if target_idx is not None and 0 <= target_idx < len(devices):
        dev = devices[target_idx]
        try:
            hostapi = sd.query_hostapis(dev['hostapi'])['name']
            if dev['max_output_channels'] > 0 and hostapi in ['Windows WASAPI', 'MME'] and "Sound Mapper" not in dev['name']:
                full_name = get_full_dev_name(dev, hostapi)
                if full_name == target_name or dev['name'] == target_name:
                    return target_idx
        except:
            pass

    # 2. Try exact name match (either full name or base name)
    for idx, dev in enumerate(devices):
        try:
            hostapi = sd.query_hostapis(dev['hostapi'])['name']
            if dev['max_output_channels'] > 0 and hostapi in ['Windows WASAPI', 'MME'] and "Sound Mapper" not in dev['name']:
                full_name = get_full_dev_name(dev, hostapi)
                if full_name == target_name or dev['name'] == target_name:
                    return idx
        except:
            pass

    # 3. Try substring match
    for idx, dev in enumerate(devices):
        try:
            hostapi = sd.query_hostapis(dev['hostapi'])['name']
            if dev['max_output_channels'] > 0 and hostapi in ['Windows WASAPI', 'MME'] and "Sound Mapper" not in dev['name']:
                full_name = get_full_dev_name(dev, hostapi)
                if target_name in full_name or full_name in target_name or target_name in dev['name'] or dev['name'] in target_name:
                    return idx
        except:
            pass
            
    # 4. Fallback to integer conversion
    try:
        val = int(name_or_id)
        if 0 <= val < len(devices):
            return val
    except ValueError:
        pass
        
    return None

def resolve_input_device(name_or_id):
    if name_or_id is None:
        return None
        
    parts = str(name_or_id).split('|', 1)
    target_idx = None
    target_name = name_or_id
    if len(parts) == 2:
        try:
            target_idx = int(parts[0])
            target_name = parts[1]
        except ValueError:
            pass

    mics = sc.all_microphones(include_loopback=True)
    
    # 1. Try index-based lookup and verify name
    if target_idx is not None and 0 <= target_idx < len(mics):
        m = mics[target_idx]
        prefix = "[Loopback] " if m.isloopback else "[Input] "
        full_name = prefix + m.name
        if full_name == target_name:
            return target_idx

    # 2. Try exact name match
    for idx, m in enumerate(mics):
        prefix = "[Loopback] " if m.isloopback else "[Input] "
        full_name = prefix + m.name
        if full_name == target_name:
            return idx

    # 3. Try substring match
    for idx, m in enumerate(mics):
        prefix = "[Loopback] " if m.isloopback else "[Input] "
        full_name = prefix + m.name
        if target_name in full_name or full_name in target_name:
            return idx

    # 4. Fallback to integer conversion
    try:
        val = int(name_or_id)
        if 0 <= val < len(mics):
            return val
    except ValueError:
        pass
        
    return None

def set_device_volume_by_name(device_name, volume_level):
    """
    Finds the active render endpoint whose friendly name matches device_name (substring)
    and sets its master volume level scalar to volume_level.
    Returns the original volume level scalar so it can be restored later.
    """
    import comtypes
    from pycaw.pycaw import AudioUtilities, IMMDeviceEnumerator, EDataFlow, DEVICE_STATE
    from pycaw.constants import CLSID_MMDeviceEnumerator
    
    comtypes.CoInitialize()
    original_vol = None
    try:
        device_enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator,
            IMMDeviceEnumerator,
            comtypes.CLSCTX_ALL
        )
        collection = device_enumerator.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
        target_name_clean = device_name.lower().strip()
        
        # Remove hostapi suffix if present in device_name
        for suffix in [" (windows wasapi)", " (mme)"]:
            if target_name_clean.endswith(suffix):
                target_name_clean = target_name_clean[:-len(suffix)].strip()
        
        # Extract name if it contains '|' prefix
        if '|' in target_name_clean:
            target_name_clean = target_name_clean.split('|', 1)[1].strip()
            
        for i in range(collection.GetCount()):
            dev = collection.Item(i)
            device = AudioUtilities.CreateDevice(dev)
            friendly_name = device.FriendlyName.lower().strip()
            
            if target_name_clean in friendly_name or friendly_name in target_name_clean:
                try:
                    volume_iface = device.EndpointVolume
                    original_vol = volume_iface.GetMasterVolumeLevelScalar()
                    volume_iface.SetMasterVolumeLevelScalar(volume_level, None)
                    log(f"Set volume of '{device.FriendlyName}' to {volume_level:.2f} (was {original_vol:.2f})")
                    break
                except Exception as e:
                    log(f"Failed to set volume for '{device.FriendlyName}': {e}")
    except Exception as e:
        log(f"Error setting volume for '{device_name}': {e}")
    finally:
        comtypes.CoUninitialize()
    return original_vol

def get_devices():
    global sc_mics
    outputs = []
    
    # Query active rendering and capture device friendly names via WASAPI
    active_outputs = []
    active_inputs = []
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities, IMMDeviceEnumerator, EDataFlow, DEVICE_STATE
        from pycaw.constants import CLSID_MMDeviceEnumerator
        
        comtypes.CoInitialize()
        try:
            device_enumerator = comtypes.CoCreateInstance(
                CLSID_MMDeviceEnumerator,
                IMMDeviceEnumerator,
                comtypes.CLSCTX_INPROC_SERVER
            )
            # Enumerate active render devices
            collection_render = device_enumerator.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
            for i in range(collection_render.GetCount()):
                dev = collection_render.Item(i)
                if dev is not None:
                    active_outputs.append(AudioUtilities.CreateDevice(dev).FriendlyName)
            # Enumerate active capture devices
            collection_capture = device_enumerator.EnumAudioEndpoints(EDataFlow.eCapture.value, DEVICE_STATE.ACTIVE.value)
            for i in range(collection_capture.GetCount()):
                dev = collection_capture.Item(i)
                if dev is not None:
                    active_inputs.append(AudioUtilities.CreateDevice(dev).FriendlyName)
        finally:
            comtypes.CoUninitialize()
    except Exception as e:
        log(f"Error getting active devices via Pycaw: {e}")
    
    # Check if there are any Windows WASAPI output devices
    has_wasapi = False
    for dev in sd.query_devices():
        try:
            hostapi = sd.query_hostapis(dev['hostapi'])['name']
            if dev['max_output_channels'] > 0 and hostapi == 'Windows WASAPI' and "Sound Mapper" not in dev['name']:
                has_wasapi = True
                break
        except: pass
        
    allowed_apis = ['Windows WASAPI'] if has_wasapi else ['Windows WASAPI', 'MME']
    
    # Helper to check active status with flexible matching
    def is_device_active(dev_name, active_list):
        if not active_list:
            return True
        dev_name_clean = dev_name.strip().lower()
        for active_name in active_list:
            active_clean = active_name.strip().lower()
            if dev_name_clean == active_clean or active_clean in dev_name_clean or dev_name_clean in active_clean:
                return True
        return False

    for idx, dev in enumerate(sd.query_devices()):
        try:
            hostapi = sd.query_hostapis(dev['hostapi'])['name']
            if dev['max_output_channels'] > 0 and hostapi in allowed_apis and "Sound Mapper" not in dev['name']:
                if not is_device_active(dev['name'], active_outputs):
                    continue
                stable_name = f"{dev['name']} ({hostapi})"
                stable_id = f"{idx}|{stable_name}"
                outputs.append({"id": stable_id, "name": stable_name})
        except: pass
    inputs = []
    try:
        sc_mics = sc.all_microphones(include_loopback=True)
        for idx, m in enumerate(sc_mics):
            if m.isloopback:
                if not is_device_active(m.name, active_outputs):
                    continue
            else:
                if not is_device_active(m.name, active_inputs):
                    continue
            prefix = "[Loopback] " if m.isloopback else "[Input] "
            full_name = prefix + m.name
            stable_id = f"{idx}|{full_name}"
            inputs.append({"id": stable_id, "name": full_name})
    except Exception as e:
        log(f"Error enumerating inputs: {e}")
    return {"outputs": outputs, "inputs": inputs}

queue_drop_counts = {}
def push_to_queue(q, data, name="queue"):
    global queue_drop_counts
    # Prune queue to keep size <= 1, ensuring zero lag (minimal latency)
    while q.qsize() > 0:
        try:
            q.get_nowait()
        except queue.Empty:
            break
    try:
        q.put_nowait(data)
    except queue.Full:
        pass

def capture_thread_func(mic, bs, fs):
    global routing_active, current_audio_format, last_data_timestamp, current_peaks, last_multichannel_time, current_input_channels, is_multichannel
    import comtypes
    comtypes.CoInitialize()
    try:
        log(f"Capture thread started: {mic.name}")
        channel_log_counter = 0
        rear_zero_count = 0
        warned_rear = False
        
        while routing_active:
            try:
                with mic.recorder(samplerate=fs, blocksize=bs) as recorder:
                    while routing_active:
                        data = recorder.record(numframes=bs)
                        last_data_timestamp = time.time()
                        num_channels = data.shape[1]
                        current_input_channels = num_channels
                        
                        # Push to queues with pruning to maintain zero lag
                        push_to_queue(front_queue, data, "front_queue")
                        push_to_queue(center_queue, data, "center_queue")
                        push_to_queue(rear_queue, data, "rear_queue")
                        
                        # Update Center/LFE peaks from capture stream for visualizer
                        if num_channels >= 3:
                            current_peaks[2] = float(np.max(np.abs(data[:, 2])))
                        else:
                            current_peaks[2] = 0.0
                        if num_channels >= 4:
                            current_peaks[3] = float(np.max(np.abs(data[:, 3])))
                        else:
                            current_peaks[3] = 0.0
                        
                        # Dynamic multichannel detection (lock Discrete Mode if Center, LFE, or Surround channels are active!)
                        if num_channels >= 6:
                            has_multichannel_signal = (
                                np.max(np.abs(data[:, 2])) > 0.002 or  # Center
                                np.max(np.abs(data[:, 3])) > 0.002 or  # LFE
                                np.max(np.abs(data[:, 4:num_channels])) > 0.002  # Surrounds
                            )
                            if has_multichannel_signal:
                                last_multichannel_time = time.time()
                        
                        # Update shared multichannel state with 15.0 second timeout
                        is_multichannel = (time.time() - last_multichannel_time) < 15.0
                        
                        # Log channel info periodically for debugging
                        channel_log_counter += 1
                        if channel_log_counter <= 3 or channel_log_counter % 500 == 0:
                            ch_peaks = [f"ch{i}={np.max(np.abs(data[:, i])):.4f}" for i in range(num_channels)]
                            log(f"Capture block {channel_log_counter}: shape={data.shape}, channels={num_channels}, {', '.join(ch_peaks)}")
                        
                        # Track if rear/surround channels are always zero (VAC config issue)
                        if num_channels >= 6 and np.max(np.abs(data[:, 0:2])) > 0.01:
                            if num_channels >= 8:
                                is_rear_zero = np.max(np.abs(data[:, 4:6])) < 0.0001 and np.max(np.abs(data[:, 6:8])) < 0.0001
                            else:
                                is_rear_zero = np.max(np.abs(data[:, 4:6])) < 0.0001
                            
                            if is_rear_zero:
                                rear_zero_count += 1
                            else:
                                rear_zero_count = 0
                                warned_rear = False
                        
                        if rear_zero_count >= 50 and not warned_rear:
                            warned_rear = True
                            log("WARNING: Rear channels (4,5/6,7) are consistently ZERO while front has audio!")
                            log("WARNING: Your Virtual Audio Cable may need 5.1/7.1 speaker configuration in Windows Sound Settings.")
                            log("WARNING: Right-click speaker icon -> Sound settings -> Virtual Audio Cable -> Configure -> Select 5.1 Surround or 7.1 Surround")
                        
                        # Format detection
                        if num_channels >= 6:
                            has_center = np.max(np.abs(data[:, 2])) > 0.002
                            has_front = np.max(np.abs(data[:, 0:2])) > 0.002
                            
                            if is_multichannel:
                                if num_channels >= 8:
                                    current_audio_format = "7.1 Surround 3F4M/LFE (32-bit f32l)"
                                else:
                                    current_audio_format = "5.1 Surround 3F2M/LFE (32-bit f32l)"
                            elif has_center and has_front:
                                current_audio_format = f"Stereo+Center ({num_channels}ch) - No rear"
                            elif has_front:
                                current_audio_format = f"Stereo (on {num_channels}ch link)"
                            else:
                                current_audio_format = f"Silent ({num_channels}ch)"
                        else:
                            current_audio_format = f"Stereo ({num_channels}ch)"
            except Exception as inner_e:
                if not routing_active:
                    break
                log(f"Capture thread warning (temporary error during recording): {inner_e}")
                log("Re-initializing capture device in 1.0 second...")
                time.sleep(1.0)
    except Exception as e:
        log(f"Capture thread FATAL error: {e}")
    finally:
        comtypes.CoUninitialize()
    log("Capture thread exited")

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

def get_supported_samplerate_and_channels(device_idx, target_rate, target_channels):
    dev_info = sd.query_devices(device_idx)
    max_channels = dev_info['max_output_channels']
    default_sr = int(dev_info['default_samplerate'])
    
    # Try combinations of (target_rate, target_channels)
    try:
        sd.check_output_settings(device=device_idx, samplerate=target_rate, channels=target_channels)
        return target_rate, target_channels
    except:
        pass
        
    try:
        sd.check_output_settings(device=device_idx, samplerate=target_rate, channels=max_channels)
        return target_rate, max_channels
    except:
        pass

    try:
        sd.check_output_settings(device=device_idx, samplerate=default_sr, channels=target_channels)
        return default_sr, target_channels
    except:
        pass

    try:
        sd.check_output_settings(device=device_idx, samplerate=default_sr, channels=max_channels)
        return default_sr, max_channels
    except:
        pass

    for rate in [48000, 44100, 96000]:
        for ch in [target_channels, max_channels]:
            if ch > max_channels:
                continue
            try:
                sd.check_output_settings(device=device_idx, samplerate=rate, channels=ch)
                return rate, ch
            except:
                pass
                
    return default_sr, min(target_channels, max_channels)

# Playback threads
play_f_thread = None
play_r_thread = None
play_s_thread = None

def play_front_thread(device_idx, q, bs):
    global routing_active, app_master_volume, system_volume_scalar, is_loopback_input
    global vol_fl, vol_fr, vol_c, vol_lfe, vol_rl, vol_rr, front_delay_ms, current_peaks, sync_test_active, current_input_channels
    global crossover_enabled, crossover_frequency, upmix_mode, is_multichannel
    
    import comtypes
    comtypes.CoInitialize()
    try:
        # Detect supported samplerate and channels
        fs_out, ch_out = get_supported_samplerate_and_channels(device_idx, 48000, 2)
        dev_info = sd.query_devices(device_idx)
        log(f"Front playback thread started on device index: {device_idx} ({dev_info['name']}) (Using sample rate: {fs_out}, channels: {ch_out})")
        delay_line = DelayLine(samplerate=48000, channels=2, max_delay_ms=200)
        local_crossover = LocalCrossover(2)
        fade_in_frames = 0
        FADE_IN_DURATION = 9600
        sample_idx = 0
        
        # Adjust blocksize for output based on sample rate ratio
        bs_out = int(round(bs * fs_out / 48000))
        
        stream = sd.OutputStream(device=device_idx, samplerate=fs_out, channels=ch_out, blocksize=bs_out, latency='low')
        with stream:
            while routing_active:
                try:
                    data = q.get(timeout=0.05)
                except queue.Empty:
                    data = np.zeros((bs, current_input_channels), dtype=np.float32)
                
                frames = data.shape[0]
                ch_in = data.shape[1]
                
                out_block = np.zeros((frames, 2), dtype=np.float32)
                
                if sync_test_active:
                    # Generate ticking sound
                    noise_block = get_test_noise_block(sample_idx, frames)
                    out_block[:, 0] = noise_block[:, 0]
                    out_block[:, 1] = noise_block[:, 1]
                    sample_idx += frames
                else:
                    out_block[:, 0] = data[:, 0] * vol_fl
                    out_block[:, 1] = data[:, 1] * vol_fr
                    if ch_in >= 3:
                        c = data[:, 2] * vol_c * 0.5
                        out_block[:, 0] += c
                        out_block[:, 1] += c
                    if ch_in >= 4 and not crossover_enabled:
                        l = data[:, 3] * vol_lfe * 0.5
                        out_block[:, 0] += l
                        out_block[:, 1] += l
                        
                    if crossover_enabled:
                        local_crossover.update_coeffs()
                        
                        # Determine Rear L/R signals to extract bass from
                        if is_multichannel:
                            if ch_in >= 8:
                                rl_sig = data[:, 4] + data[:, 6]
                                rr_sig = data[:, 5] + data[:, 7]
                            elif ch_in >= 6:
                                rl_sig = data[:, 4]
                                rr_sig = data[:, 5]
                            else:
                                rl_sig = data[:, 0]
                                rr_sig = data[:, 1]
                        else:
                            if upmix_mode == 'mirror':
                                rl_sig = data[:, 0]
                                rr_sig = data[:, 1]
                            elif upmix_mode == 'matrix':
                                fl = data[:, 0]
                                fr = data[:, 1]
                                diff = fl - fr
                                c_stereo = (fl + fr) * 0.5
                                rl_sig = (diff * 1.2) - (c_stereo * 0.2) + (fl * 0.2)
                                rr_sig = (-diff * 1.2) - (c_stereo * 0.2) + (fr * 0.2)
                            else:
                                rl_sig = np.zeros(frames, dtype=np.float32)
                                rr_sig = np.zeros(frames, dtype=np.float32)
                                
                        # Sum up redirected bass for Left/Right
                        bass_to_left = (rl_sig * vol_rl) + (data[:, 3] * vol_lfe * 0.5 if ch_in >= 4 else 0.0)
                        bass_to_right = (rr_sig * vol_rr) + (data[:, 3] * vol_lfe * 0.5 if ch_in >= 4 else 0.0)
                        
                        bass_block = np.column_stack((bass_to_left, bass_to_right))
                        lp_bass = local_crossover.low_pass(bass_block)
                        
                        out_block[:, 0] += lp_bass[:, 0]
                        out_block[:, 1] += lp_bass[:, 1]
                
                # Apply Delay Line (done at 48000 Hz input rate)
                delay_line.set_delay(front_delay_ms)
                delayed = delay_line.process(out_block)
                
                # Apply Soft Clipping
                delayed = soft_clip(delayed)
                
                # Apply Fade-In
                if fade_in_frames < FADE_IN_DURATION:
                    fade_vals = (fade_in_frames + np.arange(frames)) / FADE_IN_DURATION
                    fade_vals = np.clip(fade_vals, 0.0, 1.0)
                    delayed *= fade_vals[:, np.newaxis]
                    fade_in_frames += frames
                
                # Update peak meters (before resampling/channel mapping)
                current_peaks[0] = float(np.max(np.abs(delayed[:, 0])))
                current_peaks[1] = float(np.max(np.abs(delayed[:, 1])))

                # Resample if output sample rate doesn't match 48000 Hz input rate
                if fs_out != 48000:
                    delayed = resample_block(delayed, 48000, fs_out)
                
                # Map to output channels count
                if ch_out != 2:
                    out_mapped = np.zeros((delayed.shape[0], ch_out), dtype=np.float32)
                    out_mapped[:, 0] = delayed[:, 0]
                    out_mapped[:, 1] = delayed[:, 1]
                    delayed = out_mapped
                
                stream.write(delayed)
                
    except Exception as e:
        log(f"Front playback thread FATAL error: {e}")
    finally:
        comtypes.CoUninitialize()
    log("Front playback thread exited")

def play_rear_thread(device_idx, q, bs):
    global routing_active, app_master_volume, system_volume_scalar, is_loopback_input
    global vol_rl, vol_rr, rear_delay_ms, current_peaks, sync_test_active, current_input_channels
    global upmix_mode, last_multichannel_time, is_multichannel
    global crossover_enabled, crossover_frequency
    
    import comtypes
    comtypes.CoInitialize()
    try:
        # Detect supported samplerate and channels
        fs_out, ch_out = get_supported_samplerate_and_channels(device_idx, 48000, 2)
        dev_info = sd.query_devices(device_idx)
        log(f"Rear playback thread started on device index: {device_idx} ({dev_info['name']}) (Using sample rate: {fs_out}, channels: {ch_out})")
        delay_line = DelayLine(samplerate=48000, channels=2, max_delay_ms=200)
        local_crossover = LocalCrossover(2)
        fade_in_frames = 0
        FADE_IN_DURATION = 9600
        sample_idx = 0
        
        # Adjust blocksize for output based on sample rate ratio
        bs_out = int(round(bs * fs_out / 48000))
        
        stream = sd.OutputStream(device=device_idx, samplerate=fs_out, channels=ch_out, blocksize=bs_out, latency='low')
        with stream:
            while routing_active:
                try:
                    data = q.get(timeout=0.05)
                except queue.Empty:
                    data = np.zeros((bs, current_input_channels), dtype=np.float32)
                
                frames = data.shape[0]
                ch_in = data.shape[1]
                
                out_block = np.zeros((frames, 2), dtype=np.float32)
                
                if sync_test_active:
                    noise_block = get_test_noise_block(sample_idx, frames)
                    out_block[:, 0] = noise_block[:, 0]
                    out_block[:, 1] = noise_block[:, 1]
                    sample_idx += frames
                else:
                    if is_multichannel:
                        if ch_in >= 8:
                            rl = data[:, 4] + data[:, 6]
                            rr = data[:, 5] + data[:, 7]
                        elif ch_in >= 6:
                            rl = data[:, 4]
                            rr = data[:, 5]
                        else:
                            rl = data[:, 0]
                            rr = data[:, 1]
                        out_block[:, 0] = rl * vol_rl
                        out_block[:, 1] = rr * vol_rr
                    else:
                        if upmix_mode == 'mirror':
                            out_block[:, 0] = data[:, 0] * vol_rl
                            out_block[:, 1] = data[:, 1] * vol_rr
                        elif upmix_mode == 'matrix':
                            # Balanced matrix upmixing with direct side-fill to maintain rich rear volume
                            fl = data[:, 0]
                            fr = data[:, 1]
                            diff = fl - fr
                            c_stereo = (fl + fr) * 0.5
                            surround_l = (diff * 1.2) - (c_stereo * 0.2) + (fl * 0.2)
                            surround_r = (-diff * 1.2) - (c_stereo * 0.2) + (fr * 0.2)
                            out_block[:, 0] = np.clip(surround_l * vol_rl, -1.0, 1.0)
                            out_block[:, 1] = np.clip(surround_r * vol_rr, -1.0, 1.0)
                        else: # 'mute'
                            out_block[:, 0] = 0.0
                            out_block[:, 1] = 0.0
                            
                if crossover_enabled:
                    local_crossover.update_coeffs()
                    out_block = local_crossover.high_pass(out_block)
                
                # Apply Delay Line (done at 48000 Hz input rate)
                delay_line.set_delay(rear_delay_ms)
                delayed = delay_line.process(out_block)
                
                # Apply Soft Clipping
                delayed = soft_clip(delayed)
                
                # Apply Fade-In
                if fade_in_frames < FADE_IN_DURATION:
                    fade_vals = (fade_in_frames + np.arange(frames)) / FADE_IN_DURATION
                    fade_vals = np.clip(fade_vals, 0.0, 1.0)
                    delayed *= fade_vals[:, np.newaxis]
                    fade_in_frames += frames
                
                # Update peak meters (before resampling/channel mapping)
                current_peaks[4] = float(np.max(np.abs(delayed[:, 0])))
                current_peaks[5] = float(np.max(np.abs(delayed[:, 1])))

                # Resample if output sample rate doesn't match 48000 Hz input rate
                if fs_out != 48000:
                    delayed = resample_block(delayed, 48000, fs_out)
                
                # Map to output channels count
                if ch_out != 2:
                    out_mapped = np.zeros((delayed.shape[0], ch_out), dtype=np.float32)
                    out_mapped[:, 0] = delayed[:, 0]
                    out_mapped[:, 1] = delayed[:, 1]
                    delayed = out_mapped
                
                stream.write(delayed)
                
    except Exception as e:
        log(f"Rear playback thread FATAL error: {e}")
    finally:
        comtypes.CoUninitialize()
    log("Rear playback thread exited")

def play_single_thread(device_idx, q, max_ch, bs):
    global routing_active, app_master_volume, system_volume_scalar, is_loopback_input
    global vol_fl, vol_fr, vol_c, vol_lfe, vol_rl, vol_rr, front_delay_ms, rear_delay_ms, current_peaks, sync_test_active, current_input_channels
    global upmix_mode, last_multichannel_time, is_multichannel
    global crossover_enabled, crossover_frequency
    
    import comtypes
    comtypes.CoInitialize()
    try:
        # Detect supported samplerate and channels
        fs_out, ch_out = get_supported_samplerate_and_channels(device_idx, 48000, max_ch)
        dev_info = sd.query_devices(device_idx)
        log(f"Single playback thread started on device index: {device_idx} ({dev_info['name']}) (Using sample rate: {fs_out}, channels: {ch_out})")
        front_delay_line = DelayLine(samplerate=48000, channels=2, max_delay_ms=200)
        rear_delay_line = DelayLine(samplerate=48000, channels=2, max_delay_ms=200)
        local_front_crossover = LocalCrossover(2)
        local_rear_crossover = LocalCrossover(2)
        local_center_crossover = LocalCrossover(1)
        local_lfe_crossover = LocalCrossover(1)
        fade_in_frames = 0
        FADE_IN_DURATION = 9600
        sample_idx = 0
        
        # Adjust blocksize for output based on sample rate ratio
        bs_out = int(round(bs * fs_out / 48000))
        
        stream = sd.OutputStream(device=device_idx, samplerate=fs_out, channels=ch_out, blocksize=bs_out, latency='low')
        with stream:
            while routing_active:
                try:
                    data = q.get(timeout=0.05)
                except queue.Empty:
                    data = np.zeros((bs, current_input_channels), dtype=np.float32)
                
                frames = data.shape[0]
                ch_in = data.shape[1]
                
                out_front = np.zeros((frames, 2), dtype=np.float32)
                out_rear = np.zeros((frames, 2), dtype=np.float32)
                
                if sync_test_active:
                    noise_block = get_test_noise_block(sample_idx, frames)
                    out_front[:, 0] = noise_block[:, 0]
                    out_front[:, 1] = noise_block[:, 1]
                    out_rear[:, 0] = noise_block[:, 0]
                    out_rear[:, 1] = noise_block[:, 1]
                    sample_idx += frames
                else:
                    # Front mix (only downmix Center/LFE if device has no dedicated hardware channels for them)
                    out_front[:, 0] = data[:, 0] * vol_fl
                    out_front[:, 1] = data[:, 1] * vol_fr
                    if ch_in >= 3 and ch_out < 3:
                        c = data[:, 2] * vol_c * 0.5
                        out_front[:, 0] += c
                        out_front[:, 1] += c
                    if ch_in >= 4 and ch_out < 4:
                        l = data[:, 3] * vol_lfe * 0.5
                        out_front[:, 0] += l
                        out_front[:, 1] += l
                    
                    # Rear mix
                    if is_multichannel:
                        if ch_in >= 8:
                            rl = data[:, 4] + data[:, 6]
                            rr = data[:, 5] + data[:, 7]
                        elif ch_in >= 6:
                            rl = data[:, 4]
                            rr = data[:, 5]
                        else:
                            rl = data[:, 0]
                            rr = data[:, 1]
                        out_rear[:, 0] = rl * vol_rl
                        out_rear[:, 1] = rr * vol_rr
                    else:
                        if upmix_mode == 'mirror':
                            out_rear[:, 0] = data[:, 0] * vol_rl
                            out_rear[:, 1] = data[:, 1] * vol_rr
                        elif upmix_mode == 'matrix':
                            # Balanced matrix upmixing with direct side-fill to maintain rich rear volume
                            fl = data[:, 0]
                            fr = data[:, 1]
                            diff = fl - fr
                            c_stereo = (fl + fr) * 0.5
                            surround_l = (diff * 1.2) - (c_stereo * 0.2) + (fl * 0.2)
                            surround_r = (-diff * 1.2) - (c_stereo * 0.2) + (fr * 0.2)
                            out_rear[:, 0] = np.clip(surround_l * vol_rl, -1.0, 1.0)
                            out_rear[:, 1] = np.clip(surround_r * vol_rr, -1.0, 1.0)
                        else: # 'mute'
                            out_rear[:, 0] = 0.0
                            out_rear[:, 1] = 0.0
                            
                if crossover_enabled:
                    local_front_crossover.update_coeffs()
                    local_rear_crossover.update_coeffs()
                    local_center_crossover.update_coeffs()
                    local_lfe_crossover.update_coeffs()
                    
                    if ch_out >= 3:
                        # 1. Sum up all main channels for bass redirection
                        bass_sum = data[:, 0] * vol_fl + data[:, 1] * vol_fr
                        if ch_in >= 3:
                            bass_sum += data[:, 2] * vol_c
                        if ch_in >= 4:
                            bass_sum += data[:, 3] * vol_lfe
                        if ch_in >= 6:
                            bass_sum += data[:, 4] * vol_rl + data[:, 5] * vol_rr
                        if ch_in >= 8:
                            bass_sum += data[:, 6] * vol_rl + data[:, 7] * vol_rr
                            
                        # 2. Low-pass filter the sum to get the subwoofer channel
                        lfe_48k = local_lfe_crossover.low_pass(bass_sum[:, np.newaxis])
                        
                        # 3. High-pass filter front and rear
                        out_front = local_front_crossover.high_pass(out_front)
                        out_rear = local_rear_crossover.high_pass(out_rear)
                    else:
                        # No subwoofer available: Front is full-range, Rear is HPF, Rear bass is redirected to Front
                        # Extract Rear L/R signals
                        if is_multichannel:
                            if ch_in >= 8:
                                rl_sig = data[:, 4] + data[:, 6]
                                rr_sig = data[:, 5] + data[:, 7]
                            elif ch_in >= 6:
                                rl_sig = data[:, 4]
                                rr_sig = data[:, 5]
                            else:
                                rl_sig = data[:, 0]
                                rr_sig = data[:, 1]
                        else:
                            if upmix_mode == 'mirror':
                                rl_sig = data[:, 0]
                                rr_sig = data[:, 1]
                            elif upmix_mode == 'matrix':
                                fl = data[:, 0]
                                fr = data[:, 1]
                                diff = fl - fr
                                c_stereo = (fl + fr) * 0.5
                                rl_sig = (diff * 1.2) - (c_stereo * 0.2) + (fl * 0.2)
                                rr_sig = (-diff * 1.2) - (c_stereo * 0.2) + (fr * 0.2)
                            else:
                                rl_sig = np.zeros(frames, dtype=np.float32)
                                rr_sig = np.zeros(frames, dtype=np.float32)
                                
                        bass_to_left = (rl_sig * vol_rl) + (data[:, 3] * vol_lfe * 0.5 if ch_in >= 4 else 0.0)
                        bass_to_right = (rr_sig * vol_rr) + (data[:, 3] * vol_lfe * 0.5 if ch_in >= 4 else 0.0)
                        
                        bass_block = np.column_stack((bass_to_left, bass_to_right))
                        lp_bass = local_front_crossover.low_pass(bass_block)
                        
                        out_front[:, 0] += lp_bass[:, 0]
                        out_front[:, 1] += lp_bass[:, 1]
                        
                        out_rear = local_rear_crossover.high_pass(out_rear)
				
                # Apply Delay Lines (done at 48000 Hz input rate)
                front_delay_line.set_delay(front_delay_ms)
                rear_delay_line.set_delay(rear_delay_ms)
                
                delayed_front = front_delay_line.process(out_front)
                delayed_rear = rear_delay_line.process(out_rear)
                
                # Apply Soft Clipping
                delayed_front = soft_clip(delayed_front)
                delayed_rear = soft_clip(delayed_rear)
                
                # Apply Fade-In
                if fade_in_frames < FADE_IN_DURATION:
                    fade_vals = (fade_in_frames + np.arange(frames)) / FADE_IN_DURATION
                    fade_vals = np.clip(fade_vals, 0.0, 1.0)
                    delayed_front *= fade_vals[:, np.newaxis]
                    delayed_rear *= fade_vals[:, np.newaxis]
                    fade_in_frames += frames
                
                # Update peaks (before resampling)
                current_peaks[0] = float(np.max(np.abs(delayed_front[:, 0])))
                current_peaks[1] = float(np.max(np.abs(delayed_front[:, 1])))
                if ch_out >= 3:
                    current_peaks[2] = float(np.max(np.abs(data[:, 2]))) if ch_in >= 3 else 0.0
                else:
                    current_peaks[2] = 0.0
                if ch_out >= 4:
                    current_peaks[3] = float(np.max(np.abs(data[:, 3]))) if ch_in >= 4 else 0.0
                else:
                    current_peaks[3] = 0.0
                current_peaks[4] = float(np.max(np.abs(delayed_rear[:, 0])))
                current_peaks[5] = float(np.max(np.abs(delayed_rear[:, 1])))
                
                # High pass Center channel at 48000 Hz if present and crossover is enabled
                if ch_in >= 3:
                    c_48k = (data[:, 2] * vol_c)[:, np.newaxis]
                    if crossover_enabled and ch_out >= 3:
                        c_48k = local_center_crossover.high_pass(c_48k)
                else:
                    c_48k = np.zeros((frames, 1), dtype=np.float32)

                # Set LFE block at 48000 Hz
                if crossover_enabled and ch_out >= 3:
                    lfe_block = lfe_48k
                elif ch_in >= 4:
                    lfe_block = (data[:, 3] * vol_lfe)[:, np.newaxis]
                else:
                    lfe_block = np.zeros((frames, 1), dtype=np.float32)
                    
                if fs_out != 48000:
                    delayed_front = resample_block(delayed_front, 48000, fs_out)
                    delayed_rear = resample_block(delayed_rear, 48000, fs_out)
                    frames_out = delayed_front.shape[0]
                    c_out_resampled = np.zeros(frames_out, dtype=np.float32)
                    lfe_out_resampled = np.zeros(frames_out, dtype=np.float32)
                    if ch_out >= 3:
                        c_out_resampled = resample_block(c_48k, 48000, fs_out)[:, 0]
                    if ch_out >= 4:
                        lfe_out_resampled = resample_block(lfe_block, 48000, fs_out)[:, 0]
                else:
                    frames_out = frames
                    c_out_resampled = c_48k[:, 0]
                    lfe_out_resampled = lfe_block[:, 0]
                
                # Assemble multi-channel buffer
                out_block = np.zeros((frames_out, ch_out), dtype=np.float32)
                
                # Channels 0,1: Front L, Front R
                out_block[:, 0] = delayed_front[:, 0]
                out_block[:, 1] = delayed_front[:, 1]
                
                # Channel 2: Center
                if ch_out >= 3:
                    out_block[:, 2] = 0.0 if sync_test_active else c_out_resampled
                # Channel 3: LFE
                if ch_out >= 4:
                    out_block[:, 3] = 0.0 if sync_test_active else lfe_out_resampled
                # Channels 4,5: Rear L, Rear R
                if ch_out >= 6:
                    out_block[:, 4] = delayed_rear[:, 0]
                    out_block[:, 5] = delayed_rear[:, 1]
                # Channels 6,7: Surround L, Surround R
                if ch_out >= 8:
                    out_block[:, 6] = delayed_rear[:, 0]
                    out_block[:, 7] = delayed_rear[:, 1]
                
                stream.write(out_block)
                
    except Exception as e:
        log(f"Single playback thread FATAL error: {e}")
    finally:
        comtypes.CoUninitialize()
    log("Single playback thread exited")


def play_3dev_front_sub_thread(device_idx, q, bs):
    global routing_active, app_master_volume, system_volume_scalar, is_loopback_input
    global vol_fl, vol_fr, vol_c, vol_lfe, vol_rl, vol_rr, front_delay_ms, current_peaks, sync_test_active, current_input_channels
    global crossover_enabled, crossover_frequency, is_multichannel
    
    import comtypes
    comtypes.CoInitialize()
    try:
        # Detect supported samplerate and channels
        fs_out, ch_out = get_supported_samplerate_and_channels(device_idx, 48000, 2)
        dev_info = sd.query_devices(device_idx)
        log(f"3-device Front/Sub playback thread started on device index: {device_idx} ({dev_info['name']}) (Using sample rate: {fs_out}, channels: {ch_out})")
        delay_line = DelayLine(samplerate=48000, channels=2, max_delay_ms=200)
        local_front_crossover = LocalCrossover(2)
        local_lfe_crossover = LocalCrossover(1)
        fade_in_frames = 0
        FADE_IN_DURATION = 9600
        sample_idx = 0
        
        # Adjust blocksize for output based on sample rate ratio
        bs_out = int(round(bs * fs_out / 48000))
        
        stream = sd.OutputStream(device=device_idx, samplerate=fs_out, channels=ch_out, blocksize=bs_out, latency='low')
        with stream:
            while routing_active:
                try:
                    data = q.get(timeout=0.05)
                except queue.Empty:
                    data = np.zeros((bs, current_input_channels), dtype=np.float32)
                
                frames = data.shape[0]
                ch_in = data.shape[1]
                
                # Left/Right audio
                out_block = np.zeros((frames, 2), dtype=np.float32)
                if sync_test_active:
                    noise_block = get_test_noise_block(sample_idx, frames)
                    out_block[:, 0] = noise_block[:, 0]
                    out_block[:, 1] = noise_block[:, 1]
                    sample_idx += frames
                else:
                    out_block[:, 0] = data[:, 0] * vol_fl
                    out_block[:, 1] = data[:, 1] * vol_fr
                    
                if crossover_enabled:
                    local_front_crossover.update_coeffs()
                    out_block = local_front_crossover.high_pass(out_block)
                
                # Apply Delay Line to Front Left/Right
                delay_line.set_delay(front_delay_ms)
                delayed = delay_line.process(out_block)
                
                # Subwoofer (LFE) channel
                lfe = np.zeros(frames, dtype=np.float32)
                if not sync_test_active:
                    if crossover_enabled:
                        local_lfe_crossover.update_coeffs()
                        # Redirection sum
                        bass_sum = data[:, 0] * vol_fl + data[:, 1] * vol_fr
                        if ch_in >= 3:
                            bass_sum += data[:, 2] * vol_c
                        if ch_in >= 4:
                            bass_sum += data[:, 3] * vol_lfe
                        if ch_in >= 6:
                            bass_sum += data[:, 4] * vol_rl + data[:, 5] * vol_rr
                        if ch_in >= 8:
                            bass_sum += data[:, 6] * vol_rl + data[:, 7] * vol_rr
                            
                        # Low-pass filter the redirected bass
                        lfe = local_lfe_crossover.low_pass(bass_sum[:, np.newaxis])[:, 0]
                    else:
                        if ch_in >= 4:
                            lfe = data[:, 3] * vol_lfe
                
                # Peak meters: index 0 and 1 are Front L and R
                current_peaks[0] = float(np.max(np.abs(delayed[:, 0])))
                current_peaks[1] = float(np.max(np.abs(delayed[:, 1])))
                current_peaks[3] = float(np.max(np.abs(lfe))) # Index 3 is Sub/LFE peak
                
                # Resample L/R and Sub separately if output sample rate doesn't match 48000 Hz input rate
                if fs_out != 48000:
                    delayed = resample_block(delayed, 48000, fs_out)
                    lfe_block = lfe[:, np.newaxis]
                    lfe_resampled = resample_block(lfe_block, 48000, fs_out)[:, 0]
                else:
                    lfe_resampled = lfe
                
                # Map to output channels count
                frames_out = delayed.shape[0]
                out_mapped = np.zeros((frames_out, ch_out), dtype=np.float32)
                out_mapped[:, 0] = delayed[:, 0]
                if ch_out >= 2:
                    out_mapped[:, 1] = delayed[:, 1]
                
                # Subwoofer routing:
                if ch_out >= 4:
                    out_mapped[:, 3] = lfe_resampled  # Channel 3 is LFE in 5.1/7.1 layout
                elif ch_out == 3:
                    out_mapped[:, 2] = lfe_resampled  # Channel 2 is standard for 2.1 layouts
                else:
                    # Mixed back into L/R if output device is only stereo
                    out_mapped[:, 0] += lfe_resampled * 0.5
                    if ch_out >= 2:
                        out_mapped[:, 1] += lfe_resampled * 0.5
                
                # Apply Soft Clipping
                out_mapped = soft_clip(out_mapped)
                
                # Apply Fade-In
                if fade_in_frames < FADE_IN_DURATION:
                    fade_vals = (fade_in_frames + np.arange(frames_out)) / FADE_IN_DURATION
                    fade_vals = np.clip(fade_vals, 0.0, 1.0)
                    out_mapped *= fade_vals[:, np.newaxis]
                    fade_in_frames += frames_out
                
                stream.write(out_mapped)
                
    except Exception as e:
        log(f"3-device Front/Sub playback thread FATAL error: {e}")
    finally:
        comtypes.CoUninitialize()
    log("3-device Front/Sub playback thread exited")


def play_3dev_center_thread(device_idx, q, bs):
    global routing_active, app_master_volume, system_volume_scalar, is_loopback_input
    global vol_c, center_delay_ms, current_peaks, sync_test_active, current_input_channels, upmix_mode
    global crossover_enabled, crossover_frequency
    
    import comtypes
    comtypes.CoInitialize()
    try:
        # Detect supported samplerate and channels
        fs_out, ch_out = get_supported_samplerate_and_channels(device_idx, 48000, 1)
        dev_info = sd.query_devices(device_idx)
        log(f"3-device Center playback thread started on device index: {device_idx} ({dev_info['name']}) (Using sample rate: {fs_out}, channels: {ch_out})")
        delay_line = DelayLine(samplerate=48000, channels=1, max_delay_ms=200)
        local_crossover = LocalCrossover(1)
        fade_in_frames = 0
        FADE_IN_DURATION = 9600
        
        # Adjust blocksize for output based on sample rate ratio
        bs_out = int(round(bs * fs_out / 48000))
        
        stream = sd.OutputStream(device=device_idx, samplerate=fs_out, channels=ch_out, blocksize=bs_out, latency='low')
        with stream:
            while routing_active:
                try:
                    data = q.get(timeout=0.05)
                except queue.Empty:
                    data = np.zeros((bs, current_input_channels), dtype=np.float32)
                
                frames = data.shape[0]
                ch_in = data.shape[1]
                
                # Center channel processing
                c = np.zeros((frames, 1), dtype=np.float32)
                if not sync_test_active:
                    if ch_in >= 3:
                        c[:, 0] = data[:, 2] * vol_c
                    else:
                        # Stereo input upmix: Generate Center channel from mono sum if upmix mode is active
                        if upmix_mode in ['mirror', 'matrix']:
                            c[:, 0] = (data[:, 0] + data[:, 1]) * 0.5 * vol_c
                            
                if crossover_enabled:
                    local_crossover.update_coeffs()
                    c = local_crossover.high_pass(c)
                
                # Apply Delay Line to Center channel
                delay_line.set_delay(center_delay_ms)
                delayed = delay_line.process(c)
                
                # Update Center Peak Meter (index 2)
                current_peaks[2] = float(np.max(np.abs(delayed[:, 0])))
                
                # Resample if output sample rate doesn't match 48000 Hz input rate
                if fs_out != 48000:
                    delayed = resample_block(delayed, 48000, fs_out)
                
                # Map to output channels count
                frames_out = delayed.shape[0]
                out_mapped = np.zeros((frames_out, ch_out), dtype=np.float32)
                # Output to channel 0
                out_mapped[:, 0] = delayed[:, 0]
                # If Center device has 2 channels, output to channel 1 as well
                if ch_out >= 2:
                    out_mapped[:, 1] = delayed[:, 0]
                # If Center device has 3+ channels, output to channel 2 (Center index) as well
                if ch_out >= 3:
                    out_mapped[:, 2] = delayed[:, 0]
                
                # Apply Soft Clipping
                out_mapped = soft_clip(out_mapped)
                
                # Apply Fade-In
                if fade_in_frames < FADE_IN_DURATION:
                    fade_vals = (fade_in_frames + np.arange(frames_out)) / FADE_IN_DURATION
                    fade_vals = np.clip(fade_vals, 0.0, 1.0)
                    out_mapped *= fade_vals[:, np.newaxis]
                    fade_in_frames += frames_out
                
                stream.write(out_mapped)
                
    except Exception as e:
        log(f"3-device Center playback thread FATAL error: {e}")
    finally:
        comtypes.CoUninitialize()
    log("3-device Center playback thread exited")


def start_routing_internal(input_id, front_id, rear_id, center_id=None, mode="2-device"):
    global routing_active, streams, capture_thread, vol_thread, original_default_device, original_default_device_id, last_data_timestamp, last_multichannel_time, last_start_params, is_loopback_input
    global play_f_thread, play_r_thread, play_s_thread, play_c_thread
    global selected_front_device, selected_rear_device, selected_center_device, selected_input_device, routing_mode
    global front_delay_ms, rear_delay_ms, current_peaks
    
    log(f"STARTING ROUTING: Mode={mode}, Input={input_id}, Front={front_id}, Rear={rear_id}, Center={center_id}")
    if routing_active:
        stop_routing_internal()
        
    selected_input_device = input_id
    selected_front_device = front_id
    selected_rear_device = rear_id
    selected_center_device = center_id
    routing_mode = mode
    last_start_params = (input_id, front_id, rear_id, center_id, mode)
    
    current_peaks = [0.0] * 8
    routing_active = True
    last_data_timestamp = time.time()
    last_multichannel_time = 0.0
    
    try:
        bs, fs = 480, 48000
        
        # Resolve Input Device Name to use with NirCmd
        input_parts = str(input_id).split('|', 1)
        input_name = input_parts[1] if len(input_parts) == 2 else input_id
        
        nircmd_dev_name = input_name
        if nircmd_dev_name.startswith("[Loopback] "):
            nircmd_dev_name = nircmd_dev_name[len("[Loopback] "):]
        elif nircmd_dev_name.startswith("[Input] "):
            nircmd_dev_name = nircmd_dev_name[len("[Input] "):]
            
        try:
            import comtypes
            comtypes.CoInitialize()
            speakers = AudioUtilities.GetSpeakers()
            if speakers:
                original_default_device = speakers.FriendlyName
                try:
                    original_default_device_id = speakers._dev.GetId()
                except Exception as ex:
                    log(f"Failed to get original default device ID: {ex}")
                    original_default_device_id = None
            
            # Resolve nircmd_dev_name to ID
            vac_id = find_render_device_id_by_name(nircmd_dev_name)
            comtypes.CoUninitialize()
            
            if vac_id:
                subprocess.run([NIRCMD_PATH, "setdefaultsounddevice", vac_id], creationflags=subprocess.CREATE_NO_WINDOW, timeout=2.0)
                log(f"Switched default sound device to ID: {vac_id} ({nircmd_dev_name})")
            else:
                subprocess.run([NIRCMD_PATH, "setdefaultsounddevice", nircmd_dev_name], creationflags=subprocess.CREATE_NO_WINDOW, timeout=2.0)
                log(f"Switched default sound device to Name (fallback): {nircmd_dev_name}")
        except Exception as e:
            log(f"Failed to switch default device: {e}")
            
        # Wait 300ms for Windows device switch to complete
        time.sleep(0.3)
        
        # Re-fetch microphones list
        mics = sc.all_microphones(include_loopback=True)
        
        # Resolve Input Device Index
        resolved_input_idx = resolve_input_device(input_id)
        if resolved_input_idx is None:
            log(f"WARNING: Could not resolve input device '{input_id}' by name. Falling back to default input.")
            resolved_input_idx = 0
            
        if resolved_input_idx >= len(mics):
            log(f"Error: Resolved Input index {resolved_input_idx} out of range")
            routing_active = False
            return
            
        mic = mics[resolved_input_idx]
        is_loopback_input = mic.isloopback
        log(f"Resolved Input Device: {mic.name} (Index: {resolved_input_idx}), Loopback={is_loopback_input}")
        
        # Resolve Output Devices via sounddevice
        resolved_front_idx = resolve_output_device(front_id)
        resolved_rear_idx = resolve_output_device(rear_id)
        resolved_center_idx = resolve_output_device(center_id) if center_id else None
        
        if resolved_front_idx is None:
            log(f"WARNING: Could not resolve front speaker '{front_id}'. Falling back to default speaker.")
            resolved_front_idx = sd.default.device[1]
            if resolved_front_idx < 0 or resolved_front_idx is None:
                resolved_front_idx = 0
                
        if resolved_rear_idx is None:
            log(f"WARNING: Could not resolve rear speaker '{rear_id}'. Falling back to front speaker.")
            resolved_rear_idx = resolved_front_idx

        if mode == "3-device" and resolved_center_idx is None:
            log(f"WARNING: Could not resolve center speaker '{center_id}'. Falling back to front speaker.")
            resolved_center_idx = resolved_front_idx
            
        front_name = sd.query_devices(resolved_front_idx)['name']
        rear_name = sd.query_devices(resolved_rear_idx)['name']
        center_name = sd.query_devices(resolved_center_idx)['name'] if resolved_center_idx is not None else "None"
        log(f"Resolved Front Speaker Index: {resolved_front_idx} ({front_name})")
        log(f"Resolved Rear Speaker Index: {resolved_rear_idx} ({rear_name})")
        if resolved_center_idx is not None:
            log(f"Resolved Center Speaker Index: {resolved_center_idx} ({center_name})")
        
        # Store and set physical device volumes to 100%
        global original_front_volume, original_rear_volume, original_center_volume
        original_front_volume = set_device_volume_by_name(front_id, 1.0)
        
        if mode == "3-device":
            if center_id:
                original_center_volume = set_device_volume_by_name(center_id, 1.0)
            else:
                original_center_volume = None
            if rear_id and rear_id != front_id and rear_id != center_id:
                original_rear_volume = set_device_volume_by_name(rear_id, 1.0)
            else:
                original_rear_volume = None
        else:
            original_center_volume = None
            if resolved_front_idx != resolved_rear_idx:
                original_rear_volume = set_device_volume_by_name(rear_id, 1.0)
            else:
                original_rear_volume = None
            
        # Clear queues before starting
        for q in [front_queue, center_queue, rear_queue]:
            while not q.empty():
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        
        if mode == "3-device":
            log(f"THREE SPEAKER MODE: Playing Front/Sub on index {resolved_front_idx} ({front_name}), Center on index {resolved_center_idx} ({center_name}), Rear on index {resolved_rear_idx} ({rear_name})")
            play_f_thread = threading.Thread(
                target=play_3dev_front_sub_thread,
                args=(resolved_front_idx, front_queue, bs),
                daemon=True
            )
            play_c_thread = threading.Thread(
                target=play_3dev_center_thread,
                args=(resolved_center_idx, center_queue, bs),
                daemon=True
            )
            play_r_thread = threading.Thread(
                target=play_rear_thread,
                args=(resolved_rear_idx, rear_queue, bs),
                daemon=True
            )
            play_f_thread.start()
            play_c_thread.start()
            play_r_thread.start()
        else:
            # Check if Front and Rear outputs resolve to the same device
            if resolved_front_idx == resolved_rear_idx:
                # Query sounddevice to find max channels
                max_ch = sd.query_devices(resolved_front_idx)['max_output_channels']
                if max_ch < 2:
                    max_ch = 2
                    
                log(f"SINGLE SPEAKER MODE: Playing {max_ch} channels on index {resolved_front_idx} ({front_name})")
                play_s_thread = threading.Thread(
                    target=play_single_thread, 
                    args=(resolved_front_idx, front_queue, max_ch, bs), 
                    daemon=True
                )
                play_s_thread.start()
            else:
                log(f"DUAL SPEAKER MODE: Playing stereo on index {resolved_front_idx} ({front_name}) and index {resolved_rear_idx} ({rear_name})")
                play_f_thread = threading.Thread(
                    target=play_front_thread,
                    args=(resolved_front_idx, front_queue, bs),
                    daemon=True
                )
                play_r_thread = threading.Thread(
                    target=play_rear_thread,
                    args=(resolved_rear_idx, rear_queue, bs),
                    daemon=True
                )
                play_f_thread.start()
                play_r_thread.start()
            
        # Spawn capture thread and volume polling thread
        capture_thread = threading.Thread(target=capture_thread_func, args=(mic, bs, fs), daemon=True)
        vol_thread = threading.Thread(target=volume_poll_thread, daemon=True)
        
        capture_thread.start()
        vol_thread.start()
        log("Routing active and threads started successfully.")
        
    except Exception as e:
        log(f"Internal start failed: {e}")
        routing_active = False

def stop_routing_internal():
    global routing_active, capture_thread, vol_thread, original_default_device, original_default_device_id
    global play_f_thread, play_r_thread, play_s_thread, play_c_thread
    global system_volume_scalar, sync_test_active
    global original_front_volume, original_rear_volume, original_center_volume, selected_front_device, selected_rear_device, selected_center_device
    
    log("STOPPING ROUTING")
    routing_active = False
    sync_test_active = False
    
    # Drain queues to unblock threads waiting on them
    for q in [front_queue, center_queue, rear_queue]:
        while not q.empty():
            try:
                q.get_nowait()
            except queue.Empty:
                break
                
    # Wait for threads to exit
    if capture_thread and capture_thread.is_alive():
        capture_thread.join(timeout=1.0)
    capture_thread = None
    
    if vol_thread and vol_thread.is_alive():
        vol_thread.join(timeout=1.0)
    vol_thread = None
    
    if play_f_thread and play_f_thread.is_alive():
        play_f_thread.join(timeout=1.0)
    play_f_thread = None
    
    if play_r_thread and play_r_thread.is_alive():
        play_r_thread.join(timeout=1.0)
    play_r_thread = None
    
    if play_s_thread and play_s_thread.is_alive():
        play_s_thread.join(timeout=1.0)
    play_s_thread = None

    if play_c_thread and play_c_thread.is_alive():
        play_c_thread.join(timeout=1.0)
    play_c_thread = None
    
    system_volume_scalar = 1.0
    
    # Restore physical device volumes
    if original_front_volume is not None and selected_front_device is not None:
        set_device_volume_by_name(selected_front_device, original_front_volume)
        original_front_volume = None
    if original_center_volume is not None and selected_center_device is not None:
        set_device_volume_by_name(selected_center_device, original_center_volume)
        original_center_volume = None
    if original_rear_volume is not None and selected_rear_device is not None:
        set_device_volume_by_name(selected_rear_device, original_rear_volume)
        original_rear_volume = None

    if original_default_device_id:
        try:
            subprocess.run([NIRCMD_PATH, "setdefaultsounddevice", original_default_device_id], creationflags=subprocess.CREATE_NO_WINDOW, timeout=2.0)
            log(f"Reverted default sound device using ID: {original_default_device_id}")
            time.sleep(0.3)
        except Exception as e:
            log(f"Failed to revert default device using ID: {e}")
        original_default_device_id = None
        original_default_device = None
    elif original_default_device:
        try:
            subprocess.run([NIRCMD_PATH, "setdefaultsounddevice", original_default_device], creationflags=subprocess.CREATE_NO_WINDOW, timeout=2.0)
            log(f"Reverted default sound device using Name: {original_default_device}")
            time.sleep(0.3)
        except Exception as e:
            log(f"Failed to revert default device: {e}")
        original_default_device = None
        
    log("Routing stopped.")


async def handler(websocket):
    global vol_fl, vol_fr, vol_c, vol_lfe, vol_rl, vol_rr, app_master_volume, front_delay_ms, rear_delay_ms, center_delay_ms, last_start_params, last_data_timestamp
    global selected_front_device, selected_rear_device, selected_center_device, selected_input_device, upmix_mode, routing_mode
    global crossover_enabled, crossover_frequency
    log("UI Connected to WebSocket")
    devs = get_devices()
    await websocket.send(json.dumps({"type": "DEVICES", "inputs": devs["inputs"], "outputs": devs["outputs"]}))

    async def reporter():
        last_f = ""
        last_channels = 0
        while True:
            try:
                if current_audio_format != last_f or current_input_channels != last_channels:
                    await websocket.send(json.dumps({
                        "type": "AUDIO_FORMAT",
                        "format": current_audio_format,
                        "channels": current_input_channels
                    }))
                    last_f = current_audio_format
                    last_channels = current_input_channels
                if routing_active:
                    await websocket.send(json.dumps({"type": "PEAKS", "peaks": current_peaks}))
                await asyncio.sleep(0.05)
            except: break
    
    async def watchdog():
        global last_data_timestamp
        while True:
            try:
                if routing_active:
                    # Check for freeze
                    if last_data_timestamp != 0 and (time.time() - last_data_timestamp > 7.0):
                        log("WATCHDOG: Freeze detected! Attempting restart...")
                        start_routing_internal(*last_start_params)
                        last_data_timestamp = time.time()
                    
                    # Check if capture thread is dead
                    if capture_thread and not capture_thread.is_alive():
                        log("WATCHDOG: Capture thread died! Restarting...")
                        start_routing_internal(*last_start_params)
                        
                    # Check if playback threads are dead
                    res_front = resolve_output_device(selected_front_device)
                    res_rear = resolve_output_device(selected_rear_device)
                    is_single = (res_front is not None) and (res_front == res_rear)
                    
                    if is_single:
                        if play_s_thread and not play_s_thread.is_alive():
                            log("WATCHDOG: Single playback thread died! Restarting...")
                            start_routing_internal(*last_start_params)
                    else:
                        if (play_f_thread and not play_f_thread.is_alive()) or (play_r_thread and not play_r_thread.is_alive()):
                            log("WATCHDOG: Dual playback thread died! Restarting...")
                            start_routing_internal(*last_start_params)
                            
                await asyncio.sleep(2.0)
            except: break
    rep_task = asyncio.create_task(reporter())
    wd_task = asyncio.create_task(watchdog())
    try:
        async for msg in websocket:
            data = json.loads(msg)
            if data['type'] == 'START_ROUTING':
                selected_input_device = data['input_device']
                selected_front_device = data['front_device']
                selected_rear_device = data['rear_device']
                selected_center_device = data.get('center_device')
                routing_mode = data.get('mode', '2-device')
                last_start_params = (selected_input_device, selected_front_device, selected_rear_device, selected_center_device, routing_mode)
                start_routing_internal(*last_start_params)
            elif data['type'] == 'STOP_ROUTING': stop_routing_internal()
            elif data['type'] == 'START_SYNC_TEST':
                log("START_SYNC_TEST received")
                sync_test_active = True
            elif data['type'] == 'STOP_SYNC_TEST':
                log("STOP_SYNC_TEST received")
                sync_test_active = False
            elif data['type'] == 'UPDATE_VOLUME':
                if 'volFL' in data: vol_fl = float(data['volFL'])/100.0
                if 'volFR' in data: vol_fr = float(data['volFR'])/100.0
                if 'volC' in data: vol_c = float(data['volC'])/100.0
                if 'volLFE' in data: vol_lfe = float(data['volLFE'])/100.0
                if 'volRL' in data: vol_rl = float(data['volRL'])/100.0
                if 'volRR' in data: vol_rr = float(data['volRR'])/100.0
                if 'masterVolume' in data: app_master_volume = float(data['masterVolume'])/100.0
                if 'frontDelay' in data: front_delay_ms = float(data['frontDelay'])
                if 'rearDelay' in data: rear_delay_ms = float(data['rearDelay'])
                if 'centerDelay' in data: center_delay_ms = float(data['centerDelay'])
                if 'frontDevice' in data: selected_front_device = data['frontDevice']
                if 'rearDevice' in data: selected_rear_device = data['rearDevice']
                if 'centerDevice' in data: selected_center_device = data['centerDevice']
                if 'inputDevice' in data: selected_input_device = data['inputDevice']
                if 'upmixMode' in data: upmix_mode = data['upmixMode']
                if 'crossoverEnabled' in data: crossover_enabled = bool(data['crossoverEnabled'])
                if 'crossoverFrequency' in data: update_crossover_coefficients(float(data['crossoverFrequency']))
            elif data['type'] == 'TEST_TONE':
                fs = 48000
                t = np.linspace(0, 1, fs, endpoint=False)
                tone = 0.5 * np.sin(2 * np.pi * 440 * t)
                ch = data['channel']
                try:
                    device_id = data['device']
                    if routing_mode == "3-device":
                        if ch in ['FL', 'FR', 'LFE']:
                            device_id = selected_front_device
                        elif ch == 'C':
                            device_id = selected_center_device
                        elif ch in ['RL', 'RR']:
                            device_id = selected_rear_device
                    
                    resolved_device = resolve_output_device(device_id)
                    if resolved_device is not None:
                        dev_info = sd.query_devices(resolved_device)
                        max_ch = dev_info['max_output_channels']
                        log(f"Playing test tone '{ch}' on device {resolved_device} ({dev_info['name']}) with {max_ch} channels")
                        
                        tone_data = np.zeros((fs, max_ch), dtype=np.float32)
                        
                        if routing_mode == "3-device":
                            res_front = resolve_output_device(selected_front_device)
                            res_center = resolve_output_device(selected_center_device)
                            res_rear = resolve_output_device(selected_rear_device)
                            
                            if resolved_device == res_front:
                                if ch == 'FL':
                                    tone_data[:, 0] = tone
                                elif ch == 'FR':
                                    tone_data[:, 1] = tone
                                elif ch == 'LFE':
                                    if max_ch >= 4: tone_data[:, 3] = tone
                                    elif max_ch == 3: tone_data[:, 2] = tone
                                    else: tone_data[:, 0] = tone_data[:, 1] = tone * 0.7
                            elif resolved_device == res_center:
                                if ch == 'C':
                                    tone_data[:, 0] = tone
                                    if max_ch >= 2: tone_data[:, 1] = tone
                                    if max_ch >= 3: tone_data[:, 2] = tone
                            elif resolved_device == res_rear:
                                if ch == 'RL':
                                    tone_data[:, 0] = tone
                                elif ch == 'RR':
                                    tone_data[:, 1] = tone
                        else:
                            res_front = resolve_output_device(selected_front_device)
                            res_rear = resolve_output_device(selected_rear_device)
                            is_single = (res_front is not None) and (res_front == res_rear)
                            
                            if is_single:
                                # Single device multi-channel mapping
                                if ch == 'FL':
                                    tone_data[:, 0] = tone
                                elif ch == 'FR':
                                    tone_data[:, 1] = tone
                                elif ch == 'C':
                                    if max_ch >= 3: tone_data[:, 2] = tone
                                    else: tone_data[:, 0] = tone_data[:, 1] = tone * 0.7
                                elif ch == 'LFE':
                                    if max_ch >= 4: tone_data[:, 3] = tone
                                    else: tone_data[:, 0] = tone_data[:, 1] = tone * 0.7
                                elif ch == 'RL':
                                    if max_ch >= 6: tone_data[:, 4] = tone
                                    if max_ch >= 8: tone_data[:, 6] = tone
                                    if max_ch < 6: tone_data[:, 0] = tone
                                elif ch == 'RR':
                                    if max_ch >= 6: tone_data[:, 5] = tone
                                    if max_ch >= 8: tone_data[:, 7] = tone
                                    if max_ch < 6: tone_data[:, 1] = tone
                            else:
                                # Dual device mapping
                                is_rear_dev = (resolved_device == res_rear)
                                if is_rear_dev:
                                    if ch in ['RL', 'FL']:
                                        tone_data[:, 0] = tone
                                    elif ch in ['RR', 'FR']:
                                        tone_data[:, 1] = tone
                                    else:
                                        tone_data[:, 0] = tone_data[:, 1] = tone * 0.7
                                else:
                                    if ch == 'FL':
                                        tone_data[:, 0] = tone
                                    elif ch == 'FR':
                                        tone_data[:, 1] = tone
                                    elif ch == 'C':
                                        if max_ch >= 3: tone_data[:, 2] = tone
                                        else: tone_data[:, 0] = tone_data[:, 1] = tone * 0.7
                                    elif ch == 'LFE':
                                        if max_ch >= 4: tone_data[:, 3] = tone
                                        else: tone_data[:, 0] = tone_data[:, 1] = tone * 0.7
                                    else:
                                        tone_data[:, 0] = tone_data[:, 1] = tone * 0.7
                                    
                        sd.play(tone_data, samplerate=fs, device=resolved_device, blocking=False)
                    else:
                        log(f"WARNING: Could not resolve test tone device name '{data['device']}'")
                except Exception as e:
                    log(f"Test tone play failed: {e}")
    finally:
        rep_task.cancel(); wd_task.cancel()
        stop_routing_internal()

async def main():
    log("Server starting on ws://localhost:8080")
    try:
        async with websockets.serve(handler, "localhost", 8080):
            await asyncio.Future()
    except Exception as e:
        log(f"Server FATAL error: {e}")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        log(f"Global fatal error: {e}")

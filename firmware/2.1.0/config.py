"""
config.py - MyAeroGlass ESP32-C5 (Single Airport)
Unified configuration: load, save, and access settings from config.json
"""

import json
import gc

__version__ = '1.0.0'

CONFIG_FILE = 'config.json'

DEFAULTS = {
    'ssid':                '',       # WiFi network name
    'password':            '',       # WiFi password
    'hostname':            'myaeroglass',  # mDNS hostname (reachable as <name>.local)
    'icao':                '',       # Home airport ICAO code e.g. KMIC
    'api':                 'capi.myaeroglass.com',  # API hostname
    'sec':                 True,     # True = HTTPS (443), False = HTTP (80)
    'fupdate':             False,    # Firmware update pending flag (OTA)
    'bri_index':           10,       # Brightness index (0-10), 10 = full brightness
    'brightness_schedule': {         # Day/night brightness schedule
        'entries': []                # Up to 2: [{"time":"HH:MM","level":0-10}], time is UTC
    },
}

data = DEFAULTS.copy()


def load():
    """Load config from flash. Missing keys filled from DEFAULTS."""
    global data
    try:
        with open(CONFIG_FILE, 'r') as f:
            stored = json.load(f)
        for k, v in DEFAULTS.items():
            data[k] = stored.get(k, v)
        print('[config] Loaded:', _safe_repr())
    except (OSError, ValueError):
        print('[config] No config found, writing defaults.')
        save()
    gc.collect()


def save():
    """Persist current config to flash."""
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(data, f)
        print('[config] Saved:', _safe_repr())
        return True
    except Exception as e:
        print('[config] Save error:', e)
        return False


def update(patch: dict):
    """Merge patch dict into config and save. Returns True on success."""
    for k, v in patch.items():
        if k in DEFAULTS:
            data[k] = v
    return save()


def api_base_url():
    proto = 'https' if data['sec'] else 'http'
    port  = 443     if data['sec'] else 80
    return proto, data['api'], port


def _safe_repr():
    pwd    = data.get('password', '')
    masked = (pwd[:2] + '***' + pwd[-1:]) if len(pwd) > 3 else '***'
    return {k: (masked if k == 'password' else v) for k, v in data.items()}

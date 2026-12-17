"""
ota_handler.py - MyAeroGlass ESP32-C5
OTA (Over-the-Air) firmware update stub.

This module defines the hooks and data structures for OTA updates.
The actual download-and-flash implementation will be added in a future sprint.

Architecture notes (for when we build this out):
  • ESP32 MicroPython supports writing new firmware via esp.flash_write()
    or by using the 'ota' partition scheme with espota or a custom HTTP pull.
  • Recommended approach: HTTP pull from your API on a /firmware/{version} endpoint.
    Device checks /firmware/latest, compares version tag, downloads .bin if newer,
    writes to the OTA partition, validates hash, then calls machine.reset().
  • The fupdate flag in config.json is already wired in — set it True to signal
    that an update is ready.  This stub exposes that flag to main.py cleanly.

OTA integration points already in place:
  • config.data['fupdate']  — set True when update is pending
  • check_for_update()      — called periodically from main.py task
  • apply_update()          — called when fupdate is True (stub: logs and resets)
"""

import asyncio
import config

__version__ = '1.0.0'

# Interval between update checks (seconds)
CHECK_INTERVAL_S = 3600  # once per hour


async def check_for_update() -> bool:
    """
    Query the API for a newer firmware version.
    Stub: always returns False until OTA is implemented.
    Returns True if an update was found and fupdate flag was set.
    """
    # TODO: GET /firmware/latest from API, compare version string,
    #       set config.data['fupdate'] = True and call config.save() if newer.
    return False


async def apply_update():
    """
    Download and apply pending firmware update.
    Stub: logs intent and clears the flag.
    """
    print('[ota] apply_update() called — OTA not yet implemented.')
    print('[ota] Future: download firmware binary, write to OTA partition, reset.')
    config.update({'fupdate': False})


async def ota_loop():
    """
    Long-running task: checks for updates periodically.
    Wired into main.py asyncio.gather() — ready to activate.
    """
    while True:
        await asyncio.sleep(CHECK_INTERVAL_S)

        found = await check_for_update()
        if found or config.data.get('fupdate', False):
            print('[ota] Firmware update pending — applying...')
            await apply_update()

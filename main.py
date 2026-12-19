"""
main.py - MyAeroGlass ESP32-C5 (Single Airport)
Boot entry point. Orchestrates all async tasks.

GPIO summary:
  GPIO4   → NeoPixel data (9-LED external chain)
  GPIO3   → Brightness button (active-low, internal pull-up)
  GPIO27  → Onboard RGB LED (status mirror)

Button behaviour:
  Short press  (< 300 ms)     → cycle brightness
  Medium hold  (2000–7999 ms) → no action
  Long hold    (≥ 8000 ms)    → reboot device

Control: web app served by the device (http://192.168.4.1 on the AP,
         http://myaeroglass.local on the home network). No BLE.

Task map:
  wifi_handler.reconnect_loop  — monitors WiFi, reconnects on drop
  metar_handler.poll_loop      — fetches METAR every 60 s
  led_handler.LedHandler.run   — drives all LED animations
  web_server.start             — HTTP config web app on port 80
  ota_handler.ota_loop         — OTA stub
  scheduler.scheduler_loop     — brightness schedule (UTC times)
  _long_press_watcher          — 8s button hold triggers reboot
  _watchdog_task               — kicks hardware watchdog every 30s
"""

import sys
import gc
import time
import asyncio
import network
import machine
from machine import WDT

import config
import wifi_handler
import metar_handler
import led_handler
import web_server
import ota_handler
import scheduler

__version__ = '2.0.0'

gc.enable()

# ── Crash log ─────────────────────────────────────────────────────────────────
CRASH_LOG     = 'crash.log'
MAX_LOG_BYTES = 2048


def _log_crash(exc):
    try:
        try:
            with open(CRASH_LOG, 'r') as f:
                existing = f.read()
            if len(existing) > MAX_LOG_BYTES:
                existing = existing[-(MAX_LOG_BYTES // 2):]
        except OSError:
            existing = ''

        try:
            rtc = machine.RTC()
            dt  = rtc.datetime()
            ts  = f'{dt[0]}-{dt[1]:02d}-{dt[2]:02d} {dt[4]:02d}:{dt[5]:02d}:{dt[6]:02d}'
        except Exception:
            ts = 'unknown time'

        import io
        buf = io.StringIO()
        sys.print_exception(exc, buf)
        entry = f'\n--- CRASH {ts} v{__version__} ---\n{buf.getvalue()}\n'

        with open(CRASH_LOG, 'w') as f:
            f.write(existing + entry)
        print(f'[main] Crash logged to {CRASH_LOG}')
    except Exception as e:
        print('[main] Could not write crash log:', e)


# ── Shared LED context ────────────────────────────────────────────────────────
# bri_index is set to DEFAULT_BRI here as a safe fallback.
# It is immediately overwritten from config after config.load() runs in main(),
# so the persisted brightness is always used in practice.
led_ctx = {
    'base_color':      (0, 0, 0),
    'wcloop':          False,
    'wspd':            0,
    'rloop':           False,
    'rainbow':         False,
    'wled':            False,
    'long_press':      False,
    'bri_index':       led_handler.DEFAULT_BRI,   # overwritten from config in main()
    'api_error':       False,   # True after 3 consecutive API failures
    'display_mode':    'weather',   # 'weather' | 'solid' | 'pattern'
    'display_color':   (255, 255, 255),
    'pattern_type':    'rainbow_chase',  # 'rainbow_chase' | 'rainbow_fade' | 'christmas'
    'metar_cat':       '',      # last received category: 'VFR'|'MVFR'|'IFR'|'LIFR'|'STALE'|''
    'metar_wspd':      0,
    'metar_age':       None,    # observation age in minutes at time of last fetch
    'update_available': False,
    'update_version':   '',
    'ota_state':        'idle', # 'idle'|'checking'|'downloading'|'applying'|'rebooting'|'error'
    'ota_progress':     0,
    'ota_error':        None,
    'tz_offset_min':    0,     # UTC offset in minutes, set by browser on first POST
}

# ── AP setup ──────────────────────────────────────────────────────────────────
AP_SSID     = 'MyAeroGlass Gift Edition'
AP_PASSWORD = 'Squawk7600'


def _start_ap():
    ap = network.WLAN(network.AP_IF)
    ap.active(True)
    ap.config(essid=AP_SSID, password=AP_PASSWORD, authmode=network.AUTH_WPA2_PSK)
    while not ap.active():
        time.sleep_ms(100)
    print(f'[main] AP active: "{AP_SSID}" @ 192.168.4.1')


# ── Watchdog task ─────────────────────────────────────────────────────────────

async def _watchdog_task(wdt):
    while True:
        wdt.feed()
        await asyncio.sleep(30)


# ── Exception handler ─────────────────────────────────────────────────────────

async def _global_exception_handler(_loop, ctx):
    exc = ctx['exception']
    sys.print_exception(exc)
    _log_crash(exc)
    print('[main] Unhandled exception — rebooting in 3 seconds...')
    await asyncio.sleep(3)
    machine.reset()


# ── Nightly reboot ───────────────────────────────────────────────────────────

async def _nightly_reboot_task():
    await asyncio.sleep(300)   # let device fully settle after boot
    while True:
        try:
            dt = machine.RTC().datetime()
            if dt[0] >= 2024:
                offset = led_ctx.get('tz_offset_min', 0)
                local_min = (dt[4] * 60 + dt[5] + offset) % 1440
                if 180 <= local_min < 185:   # 03:00–03:04 local time
                    print('[main] Nightly reboot at 03:00 local time')
                    await asyncio.sleep(2)
                    machine.reset()
        except Exception:
            pass
        await asyncio.sleep(600)   # check every 10 minutes


# ── Long press watcher ────────────────────────────────────────────────────────

async def _long_press_watcher(led_ctx: dict):
    """8-second button hold reboots the device."""
    while True:
        if led_ctx.get('long_press', False):
            print('[main] Long-press — rebooting device...')
            led_ctx['long_press'] = False
            await asyncio.sleep(1)
            machine.reset()
        await asyncio.sleep_ms(200)


# ── Main coroutine ────────────────────────────────────────────────────────────

async def main():
    # 1. Start hardware watchdog immediately — machine.WDT() persists across
    #    soft reboots, so creating it here resets the timer before WiFi connect
    #    can exceed the previous session's remaining window.
    wdt = WDT(timeout=60000)
    print('[main] Watchdog started (60s timeout)')

    # 2. Load config — must happen before anything reads config.data
    config.load()

    # 3. Sync bri_index from config into led_ctx so the persisted brightness
    #    is used from the very first LED draw, before LedHandler.__init__ runs.
    led_ctx['bri_index'] = config.data.get('bri_index', led_handler.DEFAULT_BRI)

    # 4. Start AP
    _start_ap()

    # 5. Attempt STA WiFi connection
    print('[main] Attempting STA WiFi connection...')
    connected = await wifi_handler.connect()
    if connected:
        led_ctx['rloop'] = False
        print(f'[main] STA IP: {network.WLAN(network.STA_IF).ifconfig()[0]}')
    else:
        led_ctx['rloop'] = True
        print('[main] STA connect failed — red blink until reconnect')

    led_ctx['rainbow'] = False
    wdt.feed()

    # 6. Create LED handler — reads bri_index from config internally too,
    #    keeping self.bri_index in sync with led_ctx['bri_index']
    leds = led_handler.LedHandler()

    # 7. Run all tasks concurrently
    await asyncio.gather(
        wifi_handler.reconnect_loop(led_ctx),
        metar_handler.poll_loop(led_ctx),
        leds.run(led_ctx),
        web_server.start(led_ctx, leds, __version__, wdt),
        ota_handler.ota_loop(led_ctx, wdt, __version__),
        scheduler.scheduler_loop(led_ctx, leds),
        _long_press_watcher(led_ctx),
        _watchdog_task(wdt),
        _nightly_reboot_task(),
    )


# ── Boot ──────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    gc.collect()
    print(f'[main] MyAeroGlass v{__version__} booting on ESP32-C5')

    try:
        with open(CRASH_LOG, 'r') as f:
            log = f.read()
        if log.strip():
            print('[main] === Last crash log ===')
            print(log)
            print('[main] === End crash log ===')
    except OSError:
        pass

    loop = asyncio.get_event_loop()
    loop.set_exception_handler(_global_exception_handler)
    try:
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        print('[main] Interrupted')
    except Exception as e:
        _log_crash(e)
        print('[main] Fatal error — rebooting...')
        time.sleep(3)
        machine.reset()
    finally:
        try:
            import neopixel
            np = neopixel.NeoPixel(machine.Pin(led_handler.LED_PIN), led_handler.NUM_LEDS)
            for i in range(led_handler.NUM_LEDS):
                np[i] = (0, 0, 0)
            np.write()
        except Exception:
            pass
        asyncio.new_event_loop()

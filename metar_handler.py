"""
metar_handler.py - MyAeroGlass ESP32-C5 (Single Airport)
Fetches METAR data from the MyAeroGlass API and parses flight category,
wind speed, and observation time. Updates the shared led_ctx dict.

Sets led_ctx['api_error'] = True after 3 consecutive fetch failures,
clears it immediately on first successful response.
"""

import socket
import json
import time
import machine
import asyncio
import config
import wifi_handler

__version__ = '1.0.0'

METAR_MAX_AGE_MIN = 120
POLL_INTERVAL_S   = 60
API_ERROR_THRESHOLD = 3   # consecutive failures before api_error flag set

CATEGORY_COLOR = {
    'VFR':  (0,   255, 0),
    'MVFR': (0,   0,   255),
    'IFR':  (255, 0,   0),
    'LIFR': (155, 0,   100),
}
WHITE = (55, 55, 55)


def _parse_obs_age_minutes(obs_time_str: str):
    try:
        date_part, time_part = obs_time_str.rstrip('Z').split('T')
        yr, mo, dy = [int(x) for x in date_part.split('-')]
        hh, mm, ss = [int(x) for x in time_part.split(':')]
        obs_unix = _ymdhms_to_epoch(yr, mo, dy, hh, mm, ss)
        rtc = machine.RTC()
        dt  = rtc.datetime()
        now_unix = _ymdhms_to_epoch(dt[0], dt[1], dt[2], dt[4], dt[5], dt[6])
        return int((now_unix - obs_unix) // 60)
    except Exception as e:
        print('[metar] Age parse error:', e)
        return None


def _ymdhms_to_epoch(yr, mo, dy, hh, mm, ss) -> int:
    DPM = (0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    days = (yr - 1970) * 365
    days += (yr - 1969) // 4 - (yr - 1901) // 100 + (yr - 1601) // 400
    for m in range(1, mo):
        days += DPM[m]
    if mo > 2 and (yr % 4 == 0 and (yr % 100 != 0 or yr % 400 == 0)):
        days += 1
    days += dy - 1
    return days * 86400 + hh * 3600 + mm * 60 + ss


def _http_get(host: str, port: int, path: str, use_ssl: bool):
    try:
        ai = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        addr = ai[0][-1]
        s = socket.socket()
        s.settimeout(10)
        s.connect(addr)
        if use_ssl:
            try:
                import ssl
                s = ssl.wrap_socket(s, server_hostname=host)
            except ImportError:
                print('[metar] ssl not available — falling back to HTTP')
        request = (
            f'GET {path} HTTP/1.0\r\n'
            f'Host: {host}\r\n'
            f'Connection: close\r\n\r\n'
        )
        s.write(request.encode())
        buf = b''
        while True:
            chunk = s.read(512)
            if not chunk:
                break
            buf += chunk
        s.close()
        if b'\r\n\r\n' in buf:
            return buf.split(b'\r\n\r\n', 1)[1]
        return buf
    except Exception as e:
        print('[metar] HTTP error:', e)
        return None


def _apply_result(led_ctx: dict, category, wspd: int, obs_age_min):
    if obs_age_min is None or obs_age_min > METAR_MAX_AGE_MIN:
        print(f'[metar] METAR age={obs_age_min}min — forcing white (stale)')
        led_ctx['wled']   = True
        led_ctx['wcloop'] = False
        return
    cat = (category or '').upper()
    if cat not in CATEGORY_COLOR:
        print(f'[metar] Unknown category "{category}" — forcing white')
        led_ctx['wled']   = True
        led_ctx['wcloop'] = False
        return
    led_ctx['wled']       = False
    led_ctx['rainbow']    = False
    led_ctx['base_color'] = CATEGORY_COLOR[cat]
    if int(wspd) > 9:
        led_ctx['wspd']   = int(wspd) - 5
        led_ctx['wcloop'] = True
        print(f'[metar] {cat} wind={wspd}kt → chase animation')
    else:
        led_ctx['wcloop'] = False
        print(f'[metar] {cat} wind={wspd}kt → solid color')


async def poll_loop(led_ctx: dict):
    await asyncio.sleep(5)
    consecutive_failures = 0

    while True:
        if not wifi_handler.is_connected():
            print('[metar] WiFi down — skipping poll')
            await asyncio.sleep(POLL_INTERVAL_S)
            continue

        proto, host, port = config.api_base_url()
        icao = config.data.get('icao', '').upper()
        if not icao or not host:
            print('[metar] ICAO or API not configured')
            await asyncio.sleep(POLL_INTERVAL_S)
            continue

        path    = f'/metar/{icao}'
        use_ssl = (proto == 'https')
        print(f'[metar] Fetching {proto}://{host}:{port}{path}')

        try:
            body = _http_get(host, port, path, use_ssl)
            if body:
                payload     = json.loads(body)
                d           = payload.get('data', {})
                category    = d.get('fltCat') or d.get('fltcat')
                wspd        = int(d.get('wspd', 0))
                obs_time    = d.get('obsTime', '')
                obs_age_min = _parse_obs_age_minutes(obs_time) if obs_time else None
                print(f'[metar] cat={category} wspd={wspd} age={obs_age_min}min')
                _apply_result(led_ctx, category, wspd, obs_age_min)
                # Update METAR summary for web UI
                cat_str = (category or '').upper()
                if obs_age_min is not None and obs_age_min > METAR_MAX_AGE_MIN:
                    led_ctx['metar_cat'] = 'STALE'
                elif cat_str in CATEGORY_COLOR:
                    led_ctx['metar_cat'] = cat_str
                else:
                    led_ctx['metar_cat'] = ''
                led_ctx['metar_wspd'] = wspd
                led_ctx['metar_age']  = obs_age_min
                led_ctx['metar_icao'] = icao
                # Clear error state on success
                consecutive_failures = 0
                if led_ctx.get('api_error', False):
                    led_ctx['api_error'] = False
                    print('[metar] API reachable — clearing error state')
            else:
                consecutive_failures += 1
                print(f'[metar] Empty/no response — failure {consecutive_failures}/{API_ERROR_THRESHOLD}')
                if consecutive_failures >= API_ERROR_THRESHOLD:
                    led_ctx['api_error'] = True
                    print('[metar] API error threshold reached — white blink active')
        except Exception as e:
            consecutive_failures += 1
            print(f'[metar] Parse error: {e} — failure {consecutive_failures}/{API_ERROR_THRESHOLD}')
            if consecutive_failures >= API_ERROR_THRESHOLD:
                led_ctx['api_error'] = True
                print('[metar] API error threshold reached — white blink active')

        await asyncio.sleep(POLL_INTERVAL_S)

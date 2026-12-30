# MyAeroGlass: Project Context for Claude Code

IoT aviation weather display. Firmware (MicroPython) configured through a web app served by the device itself. Owner: Tim Lien.

Two active versions, in separate folders on Tim's Mac:
- **Single airport** (`myaeroglass_ESP32/`) — "MyAeroGlass Gift Edition", 9 LEDs
- **Quad airport** (`myaeroglass_ESP32_quad/`) — "MyAeroGlass Signature Edition", 28 LEDs (4 × 7)

## Working rules (read first)

Earlier sessions repeatedly regressed working features after full-file rewrites. These rules exist to stop that.

1. Read a file completely before editing it.
2. Targeted edits only. Never rewrite a whole file unless Tim explicitly asks.
3. One change at a time. Give one final solution, never an alternative followed by a reversal.
4. Commit to git before and after every change so any regression can be diffed and reverted.
5. Before finishing any edit, run the regression checklist for that file (bottom of this doc).
6. Never echo WiFi passwords or real credentials into files, logs or prompts. config.json on the device holds a real password; do not copy it into the repo.
7. No em dashes in prose or drafted text.
8. Tim cannot flash or run on-device for you. After a change, say exactly what he must do (copy file via Thonny, reload Metro, rebuild) and what log line proves it worked.

## Direction

Tim does NOT want a mobile app. All control happens through a web app served by the ESP32 over HTTP (`web_server.py`, port 80) at 192.168.4.1 in AP mode and at the device hostname on home WiFi. The React Native app and BLE GATT server were an earlier approach and are legacy; do not develop them further, do not delete them without asking Tim.

No access control beyond the AP password. No login on the web UI.

There is NO button on either device. It was removed (Dec 19, 2026). Do not add button handling back.

## Layout (on Tim's Mac)

Everything at the top level of each version folder (except CLAUDE.md) is copied to the root of the ESP32 with Thonny by hand. The two version folders are completely independent — no shared files. Older folders (MAG/, React Native app, BLE firmware) are legacy and not part of either project folder.

## Hardware

- SparkFun Thing Plus ESP32-C5, MicroPython v1.28.0, IDF 5.5.1
- Single: 9 NeoPixels. GPIO4 = NeoPixel data, GPIO27 = onboard status LED
- Quad: 28 NeoPixels. GPIO4 = NeoPixel data, GPIO27 = onboard status LED (mirrors airport 1)
- No button on either device.

## Firmware files (device root) — Single Airport

- `main.py`: asyncio orchestrator, crash logger, watchdog, AP setup. `led_ctx` shared dict. 8 tasks.
- `config.py` / `config.json`: persisted settings. Default config.json: `{"ssid":"","password":"","hostname":"myaeroglass","icao":"","api":"capi.myaeroglass.com","sec":true,"fupdate":false,"bri_index":10,"brightness_schedule":{"entries":[]}}`
- `led_handler.py`: NeoPixel driver, all LED animation. Single `run()` loop at 20 ms.
- `scheduler.py`: brightness scheduler (UTC times, manual_override)
- `web_server.py` + `index.html`: the control web app
- `metar_handler.py`: METAR fetch and parse, sets api_error on the shared led_ctx
- `wifi_handler.py`: connection manager, reconnect loop, RTC sync from API /time, sets mDNS hostname; `paused` flag stops reconnect loop during web-triggered scan
- `ota_handler.py`: OTA firmware update (fully implemented; download, SHA-256 verify, atomic rename, rollback via boot.py)
- `boot.py`: OTA rollback recovery on crash. Never overwritten by OTA.

### Single airport led_ctx keys

```
rloop, rainbow, wled, bri_index, api_error,
display_mode, display_color, pattern_type,
metar_cat, metar_wspd, metar_age,
update_available, update_version, ota_state, ota_progress, ota_error,
tz_offset_min
```

## Firmware files (device root) — Quad Airport

Identical file names. Key differences:

- `config.json` has `icao1`–`icao4` instead of `icao`, and default `hostname` is `myaeroglass-quad`.
- `led_handler.py`: 28 LEDs, 4 groups of 7. Weather mode is per-airport; pattern and solid affect all 28. `rloop` (WiFi lost) blinks all 28 red.
- `metar_handler.py`: polls all 4 airports sequentially with 500 ms between each; independent failure counters per airport.
- `web_server.py`: `/api/airports` replaces `/api/icao`; status includes `airports` list of 4 dicts.
- `main.py`: `led_ctx['airports']` is a list of 4 dicts (one per airport), each with: `base_color, wcloop, wspd, wled, api_error, metar_cat, metar_wspd, metar_age`.

### Quad airport led_ctx keys

```
rloop, bri_index,
display_mode, display_color, pattern_type,
update_available, update_version, ota_state, ota_progress, ota_error,
tz_offset_min,
airports: [ {base_color, wcloop, wspd, wled, api_error, metar_cat, metar_wspd, metar_age}, × 4 ]
```

## Naming

| Version | Product name | AP SSID | Default hostname | URL |
|---------|-------------|---------|-----------------|-----|
| Single | MyAeroGlass Gift Edition | MyAeroGlass Gift Edition | myaeroglass | http://myaeroglass.local |
| Quad | MyAeroGlass Signature Edition | MyAeroGlass Signature Edition | myaeroglass-quad | http://myaeroglass-quad.local |

AP password for both: in firmware config (do not copy here).

Hostname is settable in the Advanced section of the web UI. Changing it saves to config, re-registers mDNS, and reboots the device. The browser redirects to the new `.local` address after 6 seconds. This is provided for users who have more than one device on the same network; most users will never change it.

mDNS resolves reliably on iPhone and Mac. Android and some routers can be flaky — the device IP is shown in the status bar as a fallback. 192.168.4.1 always works in AP mode.

## Startup behavior

There is NO rainbow animation at boot. This is intentional. Do not add one.

## Brightness

- Array: `[0.0, 0.03, 0.07, 0.12, 0.18, 0.25, 0.35, 0.47, 0.62, 0.78, 1.0]`
- Index equals the user-facing number: 0 = Off, 1..10. DEFAULT_BRI = 10 (config default `bri_index` 10).
- There is no button. Brightness is set only via the web UI slider or the brightness schedule.
- Schedule and web UI levels are clamped 0 to 10.

## LED priority (single airport, highest first)

1. Red blink: WiFi lost (`rloop`), 400 ms
2. White blink: `api_error` (3 consecutive METAR failures, cleared on first success), 400 ms
3. Pattern mode: all 9 LEDs run the selected pattern (overrides weather)
4. Solid mode: all 9 LEDs show the selected color (overrides weather)
5. Wind chase: wind over 9 kt — animated chase on the flight category color
6. Solid white: stale METAR (over 75 minutes old) or unknown category
7. Solid flight category color

For the quad, priorities 1 and 3-4 apply to all 28 LEDs. Priority 2 and 5-7 apply per-airport group (7 LEDs each).

Colors: VFR (0,255,0), MVFR (0,0,255), IFR (255,0,0), LIFR (155,0,100). MVFR must be (0,0,255) in BOTH led_handler.py and metar_handler.py.

`api_error` means the API was unreachable. A connected network with no internet triggers consecutive METAR failures and therefore the white blink after 3 failures.

## Wind chase animation

Asymmetric: the LED directly ahead of the chase position is dimmed to 20% (dim_color), creating contrast. LEDs at or behind the chase position fade to bright at the peak and recover to the base color. All other LEDs show the base color. FADE_WIDTH = 1.0 LED.

## Display modes

Three modes, selectable in the web UI:
- `weather`: LED color driven by METAR data (default)
- `solid`: all LEDs show a fixed color (white, red, green, blue, orange, purple, cyan)
- `pattern`: all LEDs run an animation — `rainbow_chase`, `rainbow_fade`, `christmas`, or `demo`

### Demo pattern — Gift Edition

12 steps × 10 seconds, looping. Cycles through all four flight categories with three wind states each. No WiFi or METAR data required.

| Step | Category | Wind |
|------|----------|------|
| 1 | VFR | No wind |
| 2 | VFR | 10 kt chase |
| 3 | VFR | 25 kt chase |
| 4 | MVFR | No wind |
| 5 | MVFR | 10 kt chase |
| 6 | MVFR | 25 kt chase |
| 7 | IFR | No wind |
| 8 | IFR | 10 kt chase |
| 9 | IFR | 25 kt chase |
| 10 | LIFR | No wind |
| 11 | LIFR | 10 kt chase |
| 12 | LIFR | 25 kt chase |

### Demo pattern — Signature Edition

3 steps × 20 seconds, looping. Each step shows all 4 airport groups simultaneously with independent states. No WiFi or METAR data required.

| Step | Airport 1 | Airport 2 | Airport 3 | Airport 4 |
|------|-----------|-----------|-----------|-----------|
| 1 | VFR no wind | MVFR no wind | IFR no wind | LIFR no wind |
| 2 | VFR no wind | VFR 10 kt | VFR 20 kt | VFR 30 kt |
| 3 | VFR 15 kt | MVFR no wind | IFR 10 kt | LIFR 25 kt |

Wind speeds stored as `wind_kt - 5` internally (matches how metar_handler stores live wind data). The chase animation is identical to live weather mode.

## METAR behavior

- Polled every 60 seconds.
- Stale threshold: 75 minutes. Observations older than 75 minutes force solid white.
- API_ERROR_THRESHOLD: 3 consecutive failures before `api_error` is set.
- `gc.collect()` runs after every poll cycle to prevent SSL/JSON heap fragmentation.
- Quad: each airport has its own `consecutive_failures` counter; api_error on one airport only affects its 7 LEDs.

## Scheduler

- Times stored in UTC on device; browser converts local to UTC on write and UTC to local on read.
- Max 6 entries. Loop sleeps 60 s first, then checks.
- Initializes `last_scheduled_level` at boot.
- `manual_override` flag: set when brightness changes via the web UI, held until the next schedule transition, which always applies and clears it.

## Timezone

The device has no timezone knowledge. The browser silently injects `_tz` (UTC offset in minutes, e.g. -300 for CST) into every POST body. The device stores it as `led_ctx['tz_offset_min']` and uses it only for the nightly reboot at 03:00 local time.

## Durability features

- **Nightly reboot**: device reboots at 03:00 local time to clear heap fragmentation. Waits 300 s after boot before activating. Checks every 10 minutes.
- **Watchdog**: 60 s hardware WDT, fed every 30 s by `_watchdog_task`.
- **Crash log**: written to `crash.log` (max 2048 bytes, rotating). Printed at boot.
- **OTA rollback**: `boot.py` detects `ota_pending` flag on startup and restores `.bak` files automatically. After a successful OTA, `.bak` files are cleaned up immediately.

## OTA firmware update

Fully implemented in `ota_handler.py`. Current version: `2.1.0`.

Firmware is hosted on GitHub Pages:
- Gift Edition: `https://myaeroglass.github.io/myaeroglass_ESP32/firmware/`
- Signature Edition: `https://myaeroglass.github.io/myaeroglass_ESP32_quad/firmware/`

`ota_handler.py` uses hardcoded constants (not `config.api_base_url()`):
```python
OTA_HOST   = 'myaeroglass.github.io'
OTA_PREFIX = '/myaeroglass_ESP32/firmware'   # or /myaeroglass_ESP32_quad/firmware
```

Flow:
1. `ota_handler.init(wdt, __version__)` called at boot to set watchdog and current version.
2. `ota_loop()` checks once per day (90 s initial delay) — check only, never installs automatically.
3. When `update_available` is true, the web UI shows an orange notice and "Install Update" button.
4. `apply_update()` (user-triggered): downloads each file to `.tmp`, verifies SHA-256, writes `ota_pending` flag, renames live → `.bak` then `.tmp` → live, removes flag and `.bak` files, reboots.
5. If the device crashes after rename but before removing `ota_pending`, `boot.py` rolls back all `.bak` files on the next boot.

Manifest format at `/firmware/latest`: `{"version":"2.1.0","files":[{"name":"main.py","sha256":"<64-char hex>","size":8192},...]}`. Downloads: `GET /firmware/2.1.0/<name>`.

OTA_FILES (never includes boot.py or config.json):
`main.py, web_server.py, led_handler.py, metar_handler.py, wifi_handler.py, scheduler.py, config.py, ota_handler.py, index.html`

**Release workflow**: bump `__version__` in `main.py`, run `python3 make_manifest.py` from the repo root, then `git add firmware/ && git commit && git push`. Devices pick it up within 24 hours.

## Web app routes

Both versions:
```
GET  /                 -> index.html
GET  /api/status       -> full device state (never includes WiFi password)
POST /api/scan         -> start background WiFi scan
GET  /api/scan         -> {"scanning": bool, "networks": [...], "error": str|null}
POST /api/wifi         -> {"ssid": str, "password": str}
POST /api/api          -> {"api": "host", "sec": bool}
POST /api/brightness   -> {"level": 0-10}
POST /api/schedule     -> {"entries": [{"time":"HH:MM","level":0-10}]}  (max 6, [] clears)
POST /api/mode         -> {"mode":"weather"|"solid"|"pattern", "color":..., "pattern":...}
POST /api/hostname     -> {"hostname": str}  (saves, re-registers mDNS, reboots)
POST /api/ota/check    -> triggers background update check
POST /api/ota/apply    -> triggers background update download+apply
```

Single only: `POST /api/icao -> {"icao": "KMIC"}`
Quad only: `POST /api/airports -> {"airports": ["KMIC","KORD","KATL","KDFW"]}`

Every POST body silently includes `_tz` (UTC offset minutes) injected by the browser. The device reads it and stores it in `led_ctx['tz_offset_min']`.

WiFi save: config saved, then STA disconnected 1.5 s later so the reconnect loop uses the new credentials. Never call `wlan.connect()` from the web server.

Hostname save: config saved, `network.hostname()` called, device reboots after 2 s.

index.html builds all dynamic text with `textContent` (never `innerHTML` with device data). Keep it that way: SSIDs can contain quotes and angle brackets.

## Regression checklists

**led_handler.py (single)**: 11-step brightness array, DEFAULT_BRI 10; MVFR (0,0,255); no boot rainbow; priority order intact (rloop > api_error > pattern > solid > weather); weather sub-priority intact (wcloop > wled > base_color); wind chase asymmetric (dim only leading LED); no button code.

**led_handler.py (quad)**: same as single plus: 28 LEDs, LEDS_PER_GROUP 7, NUM_AIRPORTS 4; rloop blinks all 28; pattern/solid apply to all 28; weather iterates airports list; each group's wcloop uses its own chase_starts[a_idx]; onboard LED mirrors airports[0].

**web_server.py / index.html**: all POST routes validate and clamp (brightness 0 to 10, max 6 schedule entries); status never exposes password; scan sets and clears `wifi_handler.paused` in a finally block; no `wlan.connect()`; `writer.close()`/`wait_closed()` in finally; `gc.collect()` after each request; hostname validation uses character range checks (`'a' <= c <= 'z'` etc.) — not `str.isalnum()` which does not exist in MicroPython; all inputs (ssid, icao, api, hostname) are populated only on first load, never overwritten by subsequent status polls.

**scheduler.py**: 60 s loop, sleeps first, manual_override cleared on transition, levels 0 to 10, max 6 entries.

**metar_handler.py**: API_ERROR_THRESHOLD 3; consecutive_failures counter; clears api_error on first success; MVFR (0,0,255); METAR_MAX_AGE_MIN 75; gc.collect() at end of poll loop.

**ota_handler.py**: OTA_HOST and OTA_PREFIX constants used (not config.api_base_url()); init() sets _wdt and _fw_current at boot; OTA_FILES does not include boot.py or config.json; ota_pending written before any renames; .bak files cleaned up after successful apply; .tmp files cleaned up on failure.

**config.py**: DEFAULTS includes `hostname`; `update()` only saves keys present in DEFAULTS.

## Known open items

- Free RAM on both devices with the full page + server is unmeasured; check `gc.mem_free()` if anything crashes.
- mDNS hostname behavior on the real device is untested — verify `ping myaeroglass.local` works from Mac after home WiFi connect.
- The quad version has not yet been tested on hardware.

## Legacy: BLE design (reference only)

BLE and the React Native app were the original approach. They are fully replaced by the web UI. The legacy files stay in the repo for reference. Do not develop them further.

Service UUID `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`. Characteristics `6E400001-B5A3-F393-E0A9-E50E24DC000X`:

| X | Name | Notes |
|---|------|-------|
| 1 | DEVICE_INFO | read |
| 2 | WIFI_SSID | write, staged |
| 3 | WIFI_PASS | write, saves + disconnect |
| 4 | WIFI_SCAN | write+notify, chunks |
| 5 | WIFI_STATUS | notify |
| 6 | ICAO | read/write |
| 7 | API_CONFIG | read/write |
| 8 | BRIGHTNESS | read/write, uint8 0-10 |
| 9 | BRIGHTNESS_SCHEDULE | read/write, compact string |
| A | OTA_CONTROL | stub |
| B | OTA_STATUS | stub |

Hard-won aioble facts: `capture=True` on all writable chars; `connection, data = await char.written()`; seed device_info and schedule at service level not per-connection; WiFi scan: disconnect STA first, never call `wlan.connect()` while BLE active (Cache error panic); WIFI_STATUS notified twice on connect.

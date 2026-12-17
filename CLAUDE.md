# MyAeroGlass: Project Context for Claude Code

IoT aviation weather display. Firmware (MicroPython) that is configured through a WEB APP served by the device itself. Owner: Tim Lien. Active target: SINGLE airport version. Quad version is deferred.

## Direction (decided Dec 17, 2026)

Tim does NOT want a mobile app. All control happens through a web app, served by the ESP32 over HTTP (`web_server.py`, port 80) at 192.168.4.1 in AP mode ("MyAeroGlass Gift Edition") and at the device IP on home WiFi. The React Native app and BLE GATT server were an earlier approach. They are legacy: do not develop them further, and do not delete them without asking Tim. The BLE and app sections below are kept as reference for features that must be re-implemented as web routes.

Feature parity target for the web app (single airport): WiFi scan and join, ICAO, API host and HTTPS flag, brightness (0 to 10), brightness schedule (2 entries, local time shown, UTC stored), device status (WiFi, IP, firmware), and OTA firmware update (critical, see roadmap). The single-airport web app now exists (v2.0.0 firmware: `web_server.py` + `index.html`, written Dec 17, 2026, host-tested with stubs but NOT yet run on the real device). OTA is the remaining missing feature. Keep all the LED, brightness, scheduler and button behavior below unchanged.

Decisions (Tim, Dec 17, 2026):
- DONE in v2.0.0: ble_handler.py removed from main.py (no BLE at all), which also removes the WiFi+BLE "Cache error" crash risk. The scheduler moved to `scheduler.py` with its logic unchanged, including `manual_override`. The old BLE files stay in the repo (legacy/) as reference only. The aioble/ folder on the device is no longer used.
- No access control beyond the AP password. No login on the web UI.
- On the home network the page is reached at `http://myaeroglass.local` (mDNS), not by IP. Implementation: call `network.hostname('myaeroglass')` BEFORE activating the STA interface (MicroPython's ESP32 port runs an mDNS responder for the set hostname). Verify on the real device; this is untested. Fallbacks: show the device IP in a status line on the page, and keep 192.168.4.1 working in AP mode (mDNS does not apply there). Note that .local resolves reliably on iPhone and Mac; Android and some routers can be flaky, so document the IP fallback.
- Hostname conflict: if the name is taken on the network, mDNS may append a suffix. Do not assume the name; confirm by pinging it from the Mac.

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

## Layout (on Tim's Mac)

This folder (`myaeroglass-web/`) is a fresh start and the source of truth. Everything at its top level (except CLAUDE.md and README.md) is copied to the root of the ESP32 with Thonny by hand. Older folders (MAG/, the React Native app, BLE firmware) are legacy and not part of this project folder. Quad version: later, a separate folder.

## Hardware

- SparkFun Thing Plus ESP32-C5, MicroPython v1.28.0, IDF 5.5.1
- 9 NeoPixels (single). GPIO4 = NeoPixel data, GPIO3 = button, GPIO27 = onboard status LED

## Firmware files (device root)

- main.py: asyncio orchestrator, crash logger, watchdog, AP setup. `led_ctx` shared dict. v2.0.0.
- config.py / config.json: persisted settings. Default config.json: `{"ssid": "", "password": "", "icao": "KCQF", "api": "capi.myaeroglass.com", "sec": true, "fupdate": false, "bri_index": 10, "brightness_schedule": {"entries": []}}`
- led_handler.py: NeoPixel driver, button, all LED tasks
- scheduler.py: brightness scheduler (UTC times, manual_override)
- web_server.py + index.html: the control web app (see Web app notes)
- metar_handler.py: METAR fetch and parse, sets api_error
- wifi_handler.py: connection manager, reconnect loop, RTC sync from API /time, sets mDNS hostname `myaeroglass`; `paused` flag stops the reconnect loop during a web-triggered scan
- ota_handler.py: stub (see roadmap)
- boot.py: keep it a one-line comment (legacy rule from the BLE days; harmless to keep).

led_ctx keys: base_color, wcloop, wspd, rloop, rainbow, wled, long_press, ble_advertising, ble_connected, bri_index, api_error.

## Startup behavior

There is NO rainbow animation at boot. This is intentional. Do not add one.

## Brightness

- Array: `[0.0, 0.03, 0.07, 0.12, 0.18, 0.25, 0.35, 0.47, 0.62, 0.78, 1.0]`
- Index equals the user-facing number: 0 = Off, 1..10. DEFAULT_BRI = 10 (config default `bri_index` 10).
- Button short press decrements 10, 9, ... 0, then wraps to 10.
- BLE brightness and schedule levels are clamped 0 to 10 (firmware AND app).
- App slider is inverted: 10 on the left, Off on the right. BRIGHTNESS_LEVELS in constants.ts lists index 10 (label "10") down to index 0 (label "Off").

## Button

- Short press under 300 ms: cycle brightness
- Hold 2 to 8 s: no action (was BLE advertising; BLE removed)
- Hold 8 s or more: reboot

## LED priority (highest first)

1. Red blink: WiFi lost (rloop), 400 ms
2. White blink: api_error (3 consecutive METAR failures, cleared on first success), same 400 ms speed as red
3. (Blue pulse for BLE advertising and rainbow chase for BLE connected: code still present in led_handler.py but never triggers since BLE was removed. Safe to delete later if Tim agrees.)
5. Wind chase: wind over 9 kt
6. Solid white: stale or unknown METAR
7. Solid flight category color

Colors: VFR (0,255,0), MVFR (0,0,255), IFR (255,0,0), LIFR (155,0,100). MVFR must be (0,0,255) in BOTH led_handler.py and metar_handler.py.

Note: api_error means the API was unreachable, not that WiFi lost internet routing is distinguished separately. A network with no internet shows up as consecutive METAR failures, so it triggers the white blink.

## Naming

- AP SSID "MyAeroGlass Gift Edition" (single). AP password is in the firmware config; do not copy it elsewhere.
- Home network name: http://myaeroglass.local (hostname `myaeroglass`). Note: the old single main.py used AP SSID "MyAeroGlass Setup"; v2.0.0 uses "MyAeroGlass Gift Edition" per Tim. Confirm this is what he wants.

## BLE design (LEGACY, reference only; port each feature to a web route)

Service UUID `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`. Characteristics `6E400001-B5A3-F393-E0A9-E50E24DC000X`:

| X | Name | Access | Notes |
|---|------|--------|-------|
| 1 | DEVICE_INFO | read | `{"variant":1,"fw":"1.0.0"}` |
| 2 | WIFI_SSID | write | staged until password arrives |
| 3 | WIFI_PASS | write | saves creds, then `wlan.disconnect()` so reconnect loop picks them up |
| 4 | WIFI_SCAN | write+notify | write 0x01; notifies chunks |
| 5 | WIFI_STATUS | notify | `{"connected":bool,"ip":"","ssid":""}` |
| 6 | ICAO | read/write | `{"icao":"KMIC"}` |
| 7 | API_CONFIG | read/write | `{"api":"host","sec":true}` |
| 8 | BRIGHTNESS | read/write | uint8 0 to 10 |
| 9 | BRIGHTNESS_SCHEDULE | read/write | `"HH:MM,level|HH:MM,level"` or `"CLEAR"` |
| A | OTA_CONTROL | write | stub |
| B | OTA_STATUS | notify | stub |

## Hard-won aioble / ESP32-C5 facts (do not regress)

- Pattern: `async with await aioble.advertise(...) as connection:` then `await connection.disconnected(timeout_ms=None)`.
- One asyncio task per writable characteristic; cancel all on disconnect.
- Every writable characteristic needs `capture=True`. Handlers use `connection, data = await char.written()`. Without capture, written() returns only the connection.
- Capture buffer is about 20 bytes, so schedule uses the compact string, not JSON.
- Seed `device_info` and `schedule` ONCE at service level in ble_loop, not per connection (a per-connection write of a capture characteristic triggers a spurious written()).
- WiFi scan: disconnect STA first, then scan. Do NOT call `wlan.connect()` afterward or at any time while BLE is active (causes a "Cache error" panic). wifi_handler's reconnect loop handles reconnection.
- Scan chunks: header `"idx:total:"` plus 180 bytes of JSON. App splits on the first two colons only. 496-byte chunks truncate.
- WIFI_STATUS is notified twice on connect (after 1 s, then 2 s later) so the app listener is ready.
- Credential save calls `wlan.disconnect()` only.

## Scheduler

- Times stored in UTC on device; app converts local to UTC on write and UTC to local on read.
- Max 2 entries. Loop sleeps 60 s first, then checks.
- Initializes `last_scheduled_level` at boot.
- `manual_override` flag: set when brightness changes by button, held until the next schedule transition, which always applies and clears it.

## Web app notes

- Served from the device by `web_server.py` (asyncio.start_server). The page is `index.html`, streamed from flash in 512-byte chunks; it talks to the server with JSON. Routes: GET `/`, GET `/api/status`, POST `/api/scan` (starts a background scan), GET `/api/scan` (poll results), POST `/api/wifi`, `/api/icao`, `/api/api`, `/api/brightness`, `/api/schedule`. The status route never returns the WiFi password.
- WiFi scan is a background task: POST starts it, the page polls GET. It sets `wifi_handler.paused`, disconnects STA, scans, then clears `paused` so the reconnect loop reconnects. A client on the home network loses the page for a few seconds during a scan; the page tolerates failed polls.
- Saving WiFi credentials: config saved, response sent, then STA is disconnected 1.5 s later so the reconnect loop uses the new credentials. Never call `wlan.connect()` from the web server.
- The browser converts schedule times local <-> UTC (today's offset, so a stored UTC time shifts one hour in local terms across a DST change; known limitation).
- The brightness slider uses `direction: rtl` so 10 is on the left and Off on the right (Tim's earlier requirement). Flip in index.html if he wants the opposite.
- MicroPython RAM is tight: keep the HTML compact, call `gc.collect()` after each request, and do not pull external CDN assets (device AP has no internet).
- Scheduler logic and brightness behavior live in firmware and are unchanged; the web routes only write config and call `update_brightness`.
- index.html builds all dynamic text with textContent (never innerHTML with device data). Keep it that way: SSIDs can contain quotes and angle brackets.

## Legacy app architecture (MyAeroGlass/, no longer the plan)

React Native + Expo + react-native-ble-plx on Tim's iPhone 14. Build: `npx expo run:ios --device`. Metro: `cd ~/Documents/MAG/MyAeroGlass && npx expo start --dev-client`. Free Apple dev account: builds expire every 7 days (paid account pending).

Packages: react-native-ble-plx, expo-dev-client, @react-navigation/native + native-stack, react-native-screens, react-native-safe-area-context, zustand, buffer, @react-native-community/slider, @react-native-community/datetimepicker.

Key files:
- src/ble/useBle.ts: `manager` and `deviceRef` are MODULE-LEVEL singletons. `useRef` import is still required (scanTimeoutRef). `subscribeWifiStatus` is called in `connect()` before `readAllConfig()`. writeSchedule sends compact string or "CLEAR". writeBrightness clamps 0 to 10; default read 10.
- src/ble/constants.ts: UUIDs, BRIGHTNESS_LEVELS
- src/store/useDeviceStore.ts: Zustand
- src/screens/ScanScreen, HomeScreen (tabs WiFi/Airport/Display/Advanced), WifiScreen, AirportScreen, DisplayScreen, AdvancedScreen
- WifiScreen: inline password section (no modal), `keyboardShouldPersistTaps="handled"`, KeyboardAvoidingView, keyboardDidShow scrolls to end, `setIsScanning(false)` on mount, after save patches store `wifiConnected:false, wifiIp:''`.
- DisplayScreen: native DateTimePicker (spinner in modal), 12-hour AM/PM display, inverted draggable Slider 0 to 10, Save Schedule always visible.

## Regression checklists

led_handler.py: 11-step array and DEFAULT_BRI 10; button decrements and wraps to 10; MVFR (0,0,255); BLE pulse 40 ms; rainbow chase on ble_connected; api_error task in run(); no boot rainbow; priority order intact.

web_server.py / index.html: all POST routes validate and clamp (brightness 0 to 10, max 2 schedule entries); status never exposes the password; scan sets and clears `wifi_handler.paused` in a finally block; no `wlan.connect()`; writer.close()/wait_closed() in finally; gc.collect() after each request.

scheduler.py: same logic as the old BLE scheduler (60 s loop, sleeps first, manual_override cleared on transition, levels 0 to 10).

(Legacy) ble_handler.py: capture=True on all writable chars; `connection, data = await char.written()` everywhere (including _task_ota); brightness and schedule clamp 0 to 10 (NOT 8); schedule handles CLEAR; no `wlan.connect()` anywhere; wifi_pass does `wlan.disconnect()`; double WIFI_STATUS notify; service-level seed only; manual_override logic in scheduler. Watch indentation: a pasted copy once had a mis-indented `raw = ...` line in _task_schedule.

useBle.ts: module-level manager/deviceRef; useRef imported; chunk parsing by first two colons (an older copy still splits on `|` and clamps to 8, which is wrong); subscribeWifiStatus before readAllConfig; default brightness 10; clamp 0 to 10.

metar_handler.py: API_ERROR_THRESHOLD 3, consecutive_failures counter, clears api_error on first success, MVFR (0,0,255).

## Known open items

- First on-device test of v2.0.0 is still to do: AP page loads at 192.168.4.1, `ping myaeroglass.local` works on the home network, WiFi scan and join, ICAO, brightness slider, schedule round trip, button still cycles 10 to 0.
- Confirm AP SSID ("Gift Edition" vs "Setup").
- Free RAM on the device with the page + server is unmeasured; check `gc.mem_free()` if anything crashes.
- The scheduler's local-time and 11-step brightness behavior were only partly verified; re-verify through the web UI.
- Some older pasted copies of ble_handler.py and useBle.ts still use the 0 to 8 clamp. Diff the Mac files against this doc first and report discrepancies before changing anything.

## Roadmap

1. Test v2.0.0 on the device (see Known open items), fix what breaks.
2. OTA firmware updates (CRITICAL feature), delivered through the web app and/or fetched from the API. ota_handler.py is a stub (`check_for_update` returns False, `apply_update` is a no-op, `fupdate` config flag exists). Design must be power-loss safe (write to temp, verify, swap) and must not brick the device.
3. Quad airport version (28 LEDs, four ICAO values icao1..icao4): port all single changes after single is complete.
4. Mobile app: cancelled. (Apple developer account no longer needed.)

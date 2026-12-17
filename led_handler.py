"""
led_handler.py - MyAeroGlass ESP32-C5 (Single Airport)
NeoPixel driver for 9 RGB LEDs.

Wiring:
  GPIO4  → NeoPixel data line (9-LED external chain)
  GPIO3  → Brightness button (momentary push, active-low, internal pull-up)
           Wire one leg to GPIO3, other leg to GND. No external resistor needed.

Button behaviour:
  Short press  (< 300 ms)     → cycle brightness 10 → 0 (Off), then wraps to 10
                                 Saves new level to config.json immediately.
  Medium hold  (2000–7999 ms) → no action (BLE was removed; control is the web app)
  Long hold    (≥ 8000 ms)    → reboot the device

Brightness levels (11 steps, index 10 = full brightness on boot, 0 = Off):
  [0.0, 0.03, 0.07, 0.12, 0.18, 0.25, 0.35, 0.47, 0.62, 0.78, 1.0]

Brightness persistence:
  bri_index is loaded from config.json on boot and saved on every change,
  so the last-used brightness survives reboots and crashes.
  The brightness scheduler in scheduler.py and the web app also write through this same
  path, so scheduled changes are equally persistent.

led_ctx keys:
  base_color     : (r,g,b)  current flight-category colour
  wcloop         : bool     True → wind-chase animation active
  wspd           : int      wind speed in knots (controls chase speed)
  rloop          : bool     True → red blink (WiFi lost)
  rainbow        : bool     True → rainbow startup animation
  wled           : bool     True → show white LEDs (stale/unknown METAR)
  long_press     : bool     True → long-press event (main.py reboots)
  ble_advertising: bool     True → slow blue pulse (BLE advertising)
  ble_connected  : bool     True → solid dim blue (app connected)
  bri_index      : int      current brightness index (kept in sync)
"""

import time
import asyncio
import machine
import neopixel
import config

__version__ = '1.0.0'

# ── Hardware ──────────────────────────────────────────────────────────────────
LED_PIN       = 4
BUTTON_PIN    = 3
NUM_LEDS      = 9
BOARD_LED_PIN = 27

# ── Brightness ────────────────────────────────────────────────────────────────
BRIGHTNESS  = [0.0, 0.03, 0.07, 0.12, 0.18, 0.25, 0.35, 0.47, 0.62, 0.78, 1.0]
DEFAULT_BRI = 10  # index 10 = 1.0 = full brightness on boot

# ── Flight category colours ───────────────────────────────────────────────────
CATEGORY_COLOR = {
    'VFR':  (0,   255, 0),
    'MVFR': (0,   0,   255),
    'IFR':  (255, 0,   0),
    'LIFR': (155, 0,   100),
}
WHITE    = (55, 55, 55)
BLE_BLUE = (0, 0, 180)

# ── Button thresholds ─────────────────────────────────────────────────────────
BTN_DEBOUNCE_MS  = 50
BTN_SHORT_MAX_MS = 300
BTN_BLE_MIN_MS   = 2_000   # medium hold → no action (BLE removed)
BTN_REBOOT_MS    = 8_000   # long hold   → reboot


class LedHandler:
    """Drives the 9-LED NeoPixel chain, onboard status LED, and brightness button."""

    def __init__(self):
        self.np        = neopixel.NeoPixel(machine.Pin(LED_PIN, machine.Pin.OUT), NUM_LEDS)
        self.board_led = neopixel.NeoPixel(machine.Pin(BOARD_LED_PIN, machine.Pin.OUT), 1)
        self.bri_index = config.data.get('bri_index', DEFAULT_BRI)
        self._lock     = asyncio.Lock()
        print(f'[led] Brightness restored to level {self.bri_index} ({int(BRIGHTNESS[self.bri_index]*100)}%)')

    # ── Brightness helpers ────────────────────────────────────────────────────

    def _dim(self, rgb: tuple) -> tuple:
        b = BRIGHTNESS[self.bri_index]
        return (int(rgb[0] * b), int(rgb[1] * b), int(rgb[2] * b))

    def _set_all(self, rgb: tuple):
        c = self._dim(rgb)
        for i in range(NUM_LEDS):
            self.np[i] = c
        self.np.write()

    async def update_brightness(self, new_index: int, np_ctx: dict):
        """
        Apply a new brightness index and immediately redraw the current colour.
        Called by the button handler, web_server (remote), and scheduler.
        Saves to config so the level survives reboots and crashes.
        """
        anim_rainbow = np_ctx.get('rainbow', False)
        anim_wcloop  = np_ctx.get('wcloop',  False)

        async with self._lock:
            np_ctx['rainbow'] = False
            np_ctx['wcloop']  = False

        self.bri_index      = new_index
        np_ctx['bri_index'] = new_index
        config.update({'bri_index': new_index})   # persist immediately

        mode = np_ctx.get('display_mode', 'weather')
        if np_ctx.get('rloop', False) and mode == 'weather':
            rgb = (200, 0, 0)
        elif mode == 'solid':
            rgb = np_ctx.get('display_color', WHITE)
        elif mode == 'pattern':
            rgb = (0, 0, 0)
        elif np_ctx.get('ble_advertising', False) or np_ctx.get('ble_connected', False):
            rgb = BLE_BLUE
        elif np_ctx.get('wled', False):
            rgb = WHITE
        elif np_ctx.get('base_color'):
            rgb = np_ctx['base_color']
        else:
            rgb = (0, 0, 0)

        self._set_all(rgb)

        async with self._lock:
            np_ctx['rainbow'] = anim_rainbow
            np_ctx['wcloop']  = anim_wcloop

        await asyncio.sleep_ms(10)

    # ── Onboard status LED ────────────────────────────────────────────────────

    async def heartbeat_task(self, np_ctx: dict):
        """Mirror current display state on onboard LED at low brightness."""
        DIM = 0.06
        while True:
            if np_ctx.get('rloop', False):
                self.board_led[0] = (int(200 * DIM), 0, 0)
                self.board_led.write()
                await asyncio.sleep_ms(400)
                self.board_led[0] = (0, 0, 0)
                self.board_led.write()
                await asyncio.sleep_ms(400)
            elif np_ctx.get('ble_advertising', False):
                # Slow blue pulse — waiting for app
                self.board_led[0] = (0, 0, int(180 * DIM))
                self.board_led.write()
                await asyncio.sleep_ms(800)
                self.board_led[0] = (0, 0, 0)
                self.board_led.write()
                await asyncio.sleep_ms(800)
            elif np_ctx.get('ble_connected', False):
                # Solid dim blue — app connected
                self.board_led[0] = (0, 0, int(180 * DIM))
                self.board_led.write()
                await asyncio.sleep_ms(200)
            elif np_ctx.get('wled', False):
                v = int(55 * DIM)
                self.board_led[0] = (v, v, v)
                self.board_led.write()
                await asyncio.sleep_ms(200)
            elif np_ctx.get('rainbow', False):
                hue = (time.ticks_ms() // 20) % 360
                r, g, b = self._hue_to_rgb(hue)
                self.board_led[0] = (int(r * DIM), int(g * DIM), int(b * DIM))
                self.board_led.write()
                await asyncio.sleep_ms(50)
            else:
                rgb = np_ctx.get('base_color', (0, 0, 0))
                self.board_led[0] = (int(rgb[0] * DIM), int(rgb[1] * DIM), int(rgb[2] * DIM))
                self.board_led.write()
                await asyncio.sleep_ms(200)

    # ── Brightness button ─────────────────────────────────────────────────────

    async def button_task(self, np_ctx: dict):
        """
        Monitors GPIO3 for brightness button presses.

          Short press  (< 300 ms)     → cycle brightness, save to config
          Medium hold  (2000–7999 ms) → no action
          Long hold    (≥ 8000 ms)    → reboot device
        """
        btn = machine.Pin(BUTTON_PIN, machine.Pin.IN, machine.Pin.PULL_UP)
        print('[led] Button handler active on GPIO3')

        last_state     = btn.value()
        press_start    = False
        t0             = time.ticks_ms()
        press_duration = 0
        reboot_fired   = False

        while True:
            current_state = btn.value()

            # Edge detection with debounce
            if current_state != last_state:
                await asyncio.sleep_ms(BTN_DEBOUNCE_MS)
                current_state = btn.value()
                if current_state != last_state:
                    if not btn.value() and not press_start:
                        # Falling edge — button pressed
                        press_start  = True
                        reboot_fired = False
                        t0 = time.ticks_ms()
                    else:
                        # Rising edge — button released
                        press_duration = time.ticks_diff(time.ticks_ms(), t0)
                        press_start    = False
                    last_state = current_state
                    await asyncio.sleep_ms(BTN_DEBOUNCE_MS)
                else:
                    await asyncio.sleep_ms(20)
                    continue

            # While held — check long-press threshold
            if press_start:
                held = time.ticks_diff(time.ticks_ms(), t0)
                if held >= BTN_REBOOT_MS and not reboot_fired:
                    print('[led] Long-press (≥8s) — rebooting')
                    np_ctx['long_press'] = True
                    reboot_fired   = True
                    press_start    = False
                    press_duration = 0

            # Action fires on release
            if press_duration > 0 and not reboot_fired:
                if press_duration < BTN_SHORT_MAX_MS:
                    # Short press → cycle brightness bright to dim
                    idx = self.bri_index - 1
                    self.bri_index = idx if idx >= 0 else len(BRIGHTNESS) - 1
                    pct = int(BRIGHTNESS[self.bri_index] * 100)
                    print(f'[led] Brightness → level {self.bri_index} ({pct}%)')
                    await self.update_brightness(self.bri_index, np_ctx)

                elif BTN_BLE_MIN_MS <= press_duration < BTN_REBOOT_MS:
                    # Medium hold → no action (BLE removed)
                    print('[led] Medium-hold — no action')

                press_duration = 0

            await asyncio.sleep_ms(70)

    # ── BLE advertising pulse (main LED chain) ────────────────────────────────

    async def ble_pulse_task(self, np_ctx: dict):
        """
        Pulses all LEDs in slow blue while BLE advertising is active.
        Shows solid dim blue while app is connected.
        """
        step      = 0
        STEPS     = 40
        direction = 1

        while True:
            if np_ctx.get('ble_advertising', False):
                frac = step / STEPS
                val  = int(frac * 180)
                c    = self._dim((0, 0, val))
                for i in range(NUM_LEDS):
                    self.np[i] = c
                self.np.write()

                step += direction
                if step >= STEPS:
                    direction = -1
                elif step <= 0:
                    direction = 1

                await asyncio.sleep_ms(40)

            elif np_ctx.get('ble_connected', False):
                # Rainbow chase while app is connected
                for i in range(NUM_LEDS):
                    import time as _time
                    hue = (int(_time.ticks_ms() / 10) + i * (360 // NUM_LEDS)) % 360
                    self.np[i] = self._dim(self._hue_to_rgb(hue))
                self.np.write()
                await asyncio.sleep_ms(40)
            else:
                step      = 0
                direction = 1
                await asyncio.sleep_ms(100)

    # ── Rainbow startup animation ─────────────────────────────────────────────

    async def rainbow_task(self, np_ctx: dict):
        base_hue = 0
        XMAS = [(255, 0, 0), (0, 0, 0), (0, 220, 0), (0, 0, 0)]

        while True:
            mode  = np_ctx.get('display_mode', 'weather')
            ptype = np_ctx.get('pattern_type', 'rainbow_chase')

            if mode == 'pattern':
                if ptype == 'rainbow_chase':
                    for i in range(NUM_LEDS):
                        hue = (base_hue + i * (360 // NUM_LEDS)) % 360
                        self.np[i] = self._dim(self._hue_to_rgb(hue))
                    self.np.write()
                    base_hue = (base_hue + 2) % 360
                elif ptype == 'rainbow_fade':
                    hue = (time.ticks_ms() // 15) % 360
                    c = self._dim(self._hue_to_rgb(hue))
                    for i in range(NUM_LEDS):
                        self.np[i] = c
                    self.np.write()
                elif ptype == 'christmas':
                    pos = int(time.ticks_ms() // 250) % 4
                    for i in range(NUM_LEDS):
                        self.np[i] = self._dim(XMAS[(i + pos) % 4])
                    self.np.write()
            elif mode == 'weather' and np_ctx.get('rainbow', False):
                for i in range(NUM_LEDS):
                    hue = (base_hue + i * (360 // NUM_LEDS)) % 360
                    self.np[i] = self._dim(self._hue_to_rgb(hue))
                self.np.write()
                base_hue = (base_hue + 2) % 360

            await asyncio.sleep_ms(10)

    @staticmethod
    def _hue_to_rgb(h: int) -> tuple:
        h = int(h * 255 / 360)
        h = max(0, min(255, h))
        if h < 85:
            return (255 - h * 3, h * 3, 0)
        elif h < 170:
            h -= 85
            return (0, 255 - h * 3, h * 3)
        else:
            h -= 170
            return (h * 3, 0, 255 - h * 3)

    # ── Red blink (WiFi lost) ─────────────────────────────────────────────────

    async def red_blink_task(self, np_ctx: dict):
        while True:
            async with self._lock:
                blinking = (np_ctx.get('rloop', False)
                            and np_ctx.get('display_mode', 'weather') == 'weather')
            if blinking:
                self._set_all((200, 0, 0))
                await asyncio.sleep_ms(400)
                self._set_all((0, 0, 0))
                await asyncio.sleep_ms(400)
            else:
                await asyncio.sleep_ms(120)

    # ── White LED (stale / unknown METAR) ────────────────────────────────────

    async def white_led_task(self, np_ctx: dict):
        while True:
            async with self._lock:
                show = (np_ctx.get('display_mode', 'weather') == 'weather'
                        and np_ctx.get('wled', False)
                        and not np_ctx.get('rloop',           False)
                        and not np_ctx.get('api_error',       False)
                        and not np_ctx.get('rainbow',         False)
                        and not np_ctx.get('wcloop',          False)
                        and not np_ctx.get('ble_advertising', False)
                        and not np_ctx.get('ble_connected',   False))
            if show:
                self._set_all(WHITE)
            await asyncio.sleep_ms(200)

    # ── Solid colour ──────────────────────────────────────────────────────────

    async def solid_color_task(self, np_ctx: dict):
        while True:
            async with self._lock:
                mode = np_ctx.get('display_mode', 'weather')
                if mode == 'solid':
                    self._set_all(np_ctx.get('display_color', (255, 255, 255)))
                else:
                    idle = (mode == 'weather'
                            and not np_ctx.get('rloop',           False)
                            and not np_ctx.get('api_error',       False)
                            and not np_ctx.get('wcloop',          False)
                            and not np_ctx.get('rainbow',         False)
                            and not np_ctx.get('wled',            False)
                            and not np_ctx.get('ble_advertising', False)
                            and not np_ctx.get('ble_connected',   False))
                    if idle:
                        self._set_all(np_ctx.get('base_color', (0, 0, 0)))
            await asyncio.sleep_ms(200)

    # ── Wind-chase animation ──────────────────────────────────────────────────

    async def wind_chase_task(self, np_ctx: dict):
        start      = time.ticks_ms()
        FADE_WIDTH = 1.0

        while True:
            async with self._lock:
                active     = np_ctx.get('wcloop',     False)
                base_color = np_ctx.get('base_color', (0, 0, 200))
                wspd       = max(np_ctx.get('wspd',   10), 1)
                suppress   = (np_ctx.get('rloop',           False)
                              or np_ctx.get('ble_advertising', False)
                              or np_ctx.get('ble_connected',   False)
                              or np_ctx.get('api_error',       False)
                              or np_ctx.get('display_mode',    'weather') != 'weather')

            if active and not suppress:
                dark    = tuple(max(c - 10, 0)   for c in base_color)
                bright  = tuple(min(c + 100, 255) for c in base_color)
                divisor = 8000.0 * (4.0 / wspd)
                elapsed = time.ticks_diff(time.ticks_ms(), start)
                pos     = (elapsed / divisor) * NUM_LEDS

                for i in range(NUM_LEDS):
                    d = abs(i - (pos % NUM_LEDS))
                    f = 0.0 if d > FADE_WIDTH else 1.0 - (d / FADE_WIDTH)
                    pixel = tuple(int(dark[j] + f * (bright[j] - dark[j])) for j in range(3))
                    self.np[i] = self._dim(pixel)
                self.np.write()

            await asyncio.sleep_ms(40)

    # ── API error blink (white, same speed as red blink) ─────────────────────

    async def api_error_task(self, np_ctx: dict):
        """
        Blinks all LEDs white when api_error=True.
        Indicates WiFi is connected but API is unreachable.
        Clears automatically when metar_handler gets a successful response.
        Priority: below red blink, above everything else.
        """
        while True:
            async with self._lock:
                blinking = (np_ctx.get('api_error', False)
                            and not np_ctx.get('rloop', False)
                            and np_ctx.get('display_mode', 'weather') == 'weather')
            if blinking:
                self._set_all(WHITE)
                await asyncio.sleep_ms(400)
                self._set_all((0, 0, 0))
                await asyncio.sleep_ms(400)
            else:
                await asyncio.sleep_ms(120)

    # ── Combined runner ───────────────────────────────────────────────────────

    async def run(self, np_ctx: dict):
        """
        Launch all LED sub-tasks concurrently.
        Priority: red_blink > api_error > ble_pulse > wind_chase > white_led > solid_color > rainbow
        """
        await asyncio.gather(
            self.heartbeat_task(np_ctx),
            self.button_task(np_ctx),
            self.rainbow_task(np_ctx),
            self.red_blink_task(np_ctx),
            self.api_error_task(np_ctx),
            self.ble_pulse_task(np_ctx),
            self.wind_chase_task(np_ctx),
            self.white_led_task(np_ctx),
            self.solid_color_task(np_ctx),
        )

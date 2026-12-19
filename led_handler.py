# led_handler.py - MyAeroGlass ESP32-C5 (Single Airport)
# GPIO4 → NeoPixel data (9-LED chain)
# GPIO27 → Onboard RGB LED (status mirror)

import time
import asyncio
import machine
import neopixel
import config

__version__ = '1.0.0'

LED_PIN       = 4
NUM_LEDS      = 9
BOARD_LED_PIN = 27

BRIGHTNESS  = [0.0, 0.03, 0.07, 0.12, 0.18, 0.25, 0.35, 0.47, 0.62, 0.78, 1.0]
DEFAULT_BRI = 10

CATEGORY_COLOR = {
    'VFR':  (0,   255, 0),
    'MVFR': (0,   0,   255),
    'IFR':  (255, 0,   0),
    'LIFR': (155, 0,   100),
}
WHITE = (55, 55, 55)

# Demo mode: 12 steps × 10 s. wspd values match what metar_handler stores (wind_kt - 5).
_DEMO_STEPS = [
    ('VFR',  0), ('VFR',  5), ('VFR',  20),
    ('MVFR', 0), ('MVFR', 5), ('MVFR', 20),
    ('IFR',  0), ('IFR',  5), ('IFR',  20),
    ('LIFR', 0), ('LIFR', 5), ('LIFR', 20),
]
_DEMO_STEP_MS = 10_000


class LedHandler:

    def __init__(self):
        self.np        = neopixel.NeoPixel(machine.Pin(LED_PIN, machine.Pin.OUT), NUM_LEDS)
        self.board_led = neopixel.NeoPixel(machine.Pin(BOARD_LED_PIN, machine.Pin.OUT), 1)
        self.bri_index = config.data.get('bri_index', DEFAULT_BRI)
        print(f'[led] Brightness restored to level {self.bri_index} ({int(BRIGHTNESS[self.bri_index]*100)}%)')

    def _dim(self, rgb):
        b = BRIGHTNESS[self.bri_index]
        return (int(rgb[0] * b), int(rgb[1] * b), int(rgb[2] * b))

    def _set_all(self, rgb):
        c = self._dim(rgb)
        for i in range(NUM_LEDS):
            self.np[i] = c
        self.np.write()

    async def update_brightness(self, new_index, np_ctx):
        self.bri_index      = new_index
        np_ctx['bri_index'] = new_index
        config.update({'bri_index': new_index})
        mode = np_ctx.get('display_mode', 'weather')
        if mode == 'solid':
            rgb = np_ctx.get('display_color', WHITE)
        elif mode == 'pattern':
            rgb = (0, 0, 0)
        elif np_ctx.get('rloop', False):
            rgb = (200, 0, 0)
        elif np_ctx.get('wled', False):
            rgb = WHITE
        elif np_ctx.get('base_color'):
            rgb = np_ctx['base_color']
        else:
            rgb = (0, 0, 0)
        self._set_all(rgb)
        await asyncio.sleep_ms(10)

    @staticmethod
    def _hue_to_rgb(h):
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

    async def run(self, np_ctx):
        XMAS          = [(255, 0, 0), (0, 0, 0), (0, 220, 0), (0, 0, 0)]
        FADE_WIDTH    = 1.0
        BOARD_DIM     = 0.06
        base_hue      = 0
        chase_start   = time.ticks_ms()
        demo_step     = 0
        demo_step_t0  = time.ticks_ms()
        demo_chase_t0 = time.ticks_ms()

        while True:
            now  = time.ticks_ms()
            mode = np_ctx.get('display_mode', 'weather')

            # ── LED drawing ───────────────────────────────────────────────────
            blink_on = (now // 400) % 2 == 0

            if mode == 'pattern':
                ptype = np_ctx.get('pattern_type', 'rainbow_chase')
                if ptype == 'rainbow_chase':
                    for i in range(NUM_LEDS):
                        hue = (base_hue + i * (360 // NUM_LEDS)) % 360
                        self.np[i] = self._dim(self._hue_to_rgb(hue))
                    self.np.write()
                    base_hue = (base_hue + 1) % 360
                elif ptype == 'rainbow_fade':
                    hue = (now // 50) % 360
                    c = self._dim(self._hue_to_rgb(hue))
                    for i in range(NUM_LEDS):
                        self.np[i] = c
                    self.np.write()
                elif ptype == 'christmas':
                    pos = int(now // 700) % 4
                    for i in range(NUM_LEDS):
                        self.np[i] = self._dim(XMAS[(i + pos) % 4])
                    self.np.write()
                elif ptype == 'demo':
                    if time.ticks_diff(now, demo_step_t0) >= _DEMO_STEP_MS:
                        demo_step    = (demo_step + 1) % len(_DEMO_STEPS)
                        demo_step_t0  = now
                        demo_chase_t0 = now
                    cat, wspd = _DEMO_STEPS[demo_step]
                    base_color = CATEGORY_COLOR[cat]
                    if wspd == 0:
                        self._set_all(base_color)
                    else:
                        dim_color = tuple(int(c * 0.2) for c in base_color)
                        bright    = tuple(min(c + 100, 255) for c in base_color)
                        divisor   = 8000.0 * (4.0 / wspd)
                        elapsed   = time.ticks_diff(now, demo_chase_t0)
                        pos       = (elapsed / divisor) * NUM_LEDS
                        pw        = pos % NUM_LEDS
                        for i in range(NUM_LEDS):
                            sd = i - pw
                            if sd > NUM_LEDS / 2:  sd -= NUM_LEDS
                            elif sd < -NUM_LEDS / 2: sd += NUM_LEDS
                            d = abs(sd)
                            if d >= 2.0:
                                pixel = base_color
                            elif sd > 0:
                                if d < FADE_WIDTH:
                                    f = 1.0 - (d / FADE_WIDTH)
                                    pixel = tuple(int(dim_color[j] + f * (bright[j] - dim_color[j])) for j in range(3))
                                else:
                                    t = (d - FADE_WIDTH) / (2.0 - FADE_WIDTH)
                                    pixel = tuple(int(dim_color[j] + t * (base_color[j] - dim_color[j])) for j in range(3))
                            else:
                                if d < FADE_WIDTH:
                                    f = 1.0 - (d / FADE_WIDTH)
                                    pixel = tuple(int(base_color[j] + f * (bright[j] - base_color[j])) for j in range(3))
                                else:
                                    pixel = base_color
                            self.np[i] = self._dim(pixel)
                        self.np.write()

            elif mode == 'solid':
                self._set_all(np_ctx.get('display_color', (255, 255, 255)))

            else:  # weather — priority: red blink > api_error > wind chase > white > solid color
                if np_ctx.get('rloop', False):
                    self._set_all((200, 0, 0) if blink_on else (0, 0, 0))
                elif np_ctx.get('api_error', False):
                    self._set_all(WHITE if blink_on else (0, 0, 0))
                elif np_ctx.get('wcloop', False):
                    wspd       = max(np_ctx.get('wspd', 10), 1)
                    base_color = np_ctx.get('base_color', (0, 0, 200))
                    dim_color  = tuple(int(c * 0.2) for c in base_color)
                    bright     = tuple(min(c + 100, 255) for c in base_color)
                    divisor    = 8000.0 * (4.0 / wspd)
                    elapsed    = time.ticks_diff(now, chase_start)
                    pos        = (elapsed / divisor) * NUM_LEDS
                    pw = pos % NUM_LEDS
                    for i in range(NUM_LEDS):
                        sd = i - pw
                        if sd > NUM_LEDS / 2: sd -= NUM_LEDS
                        elif sd < -NUM_LEDS / 2: sd += NUM_LEDS
                        d = abs(sd)
                        if d >= 2.0:
                            pixel = base_color
                        elif sd > 0:  # ahead of chase — dip then recover
                            if d < FADE_WIDTH:
                                f = 1.0 - (d / FADE_WIDTH)
                                pixel = tuple(int(dim_color[j] + f * (bright[j] - dim_color[j])) for j in range(3))
                            else:
                                t = (d - FADE_WIDTH) / (2.0 - FADE_WIDTH)
                                pixel = tuple(int(dim_color[j] + t * (base_color[j] - dim_color[j])) for j in range(3))
                        else:  # at or behind — normal fade to base
                            if d < FADE_WIDTH:
                                f = 1.0 - (d / FADE_WIDTH)
                                pixel = tuple(int(base_color[j] + f * (bright[j] - base_color[j])) for j in range(3))
                            else:
                                pixel = base_color
                        self.np[i] = self._dim(pixel)
                    self.np.write()
                elif np_ctx.get('wled', False):
                    self._set_all(WHITE)
                else:
                    self._set_all(np_ctx.get('base_color', (0, 0, 0)))

            # ── Onboard LED ───────────────────────────────────────────────────
            if np_ctx.get('rloop', False):
                board_rgb = (int(200 * BOARD_DIM), 0, 0) if blink_on else (0, 0, 0)
            elif np_ctx.get('wled', False):
                v = int(55 * BOARD_DIM)
                board_rgb = (v, v, v)
            else:
                rgb = np_ctx.get('base_color', (0, 0, 0))
                board_rgb = (int(rgb[0] * BOARD_DIM), int(rgb[1] * BOARD_DIM), int(rgb[2] * BOARD_DIM))
            self.board_led[0] = board_rgb
            self.board_led.write()

            await asyncio.sleep_ms(20)

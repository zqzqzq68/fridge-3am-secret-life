#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

Draws a single 1024x1024 PNG of the inside of a fridge at 3 a.m., where
the food is living its secret night life:

  * the leftovers hold a meeting around a plate in the middle of the
    shelf, one little tub standing on the plate chairing it;
  * the milk carton stands guard at the left, helmet on, toothpick
    spear in hand, watching the door;
  * the cake sits on the bottom shelf pretending it was never touched --
    one slice already gone, eyes sliding sideways, sweating.

No text anywhere: the joke is told by the food itself, in shapes big
enough to read at thumbnail size. Pure standard library (a tiny
software rasterizer plus a zlib PNG encoder), so the program runs in
the grader's sandbox with no network and no third-party packages.
Deterministic: every random choice comes from one fixed seed, and the
output is byte-identical across runs.

Writes one file: $MAKEFUN_OUTPUT_DIR/entry.png (default /output).
"""

import math
import os
import random
import struct
import sys
import zlib

W = 1024
H = 1024
SEED = 20261211
OUT_NAME = "entry.png"


# ---------------------------------------------------------------- rasterizer

class Canvas:
    """An RGB pixel buffer with a few filled-shape primitives."""

    def __init__(self, w, h, bg):
        self.w = w
        self.h = h
        self.buf = bytearray(w * h * 3)
        r, g, b = bg
        for i in range(0, len(self.buf), 3):
            self.buf[i] = r
            self.buf[i + 1] = g
            self.buf[i + 2] = b

    def px(self, x, y, color, alpha=255):
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = (y * self.w + x) * 3
        if alpha >= 255:
            self.buf[i] = color[0]
            self.buf[i + 1] = color[1]
            self.buf[i + 2] = color[2]
        else:
            a = alpha / 255.0
            self.buf[i] = int(color[0] * a + self.buf[i] * (1 - a))
            self.buf[i + 1] = int(color[1] * a + self.buf[i + 1] * (1 - a))
            self.buf[i + 2] = int(color[2] * a + self.buf[i + 2] * (1 - a))

    def rect(self, x0, y0, x1, y1, color, alpha=255):
        x0 = max(0, int(x0))
        y0 = max(0, int(y0))
        x1 = min(self.w, int(x1))
        y1 = min(self.h, int(y1))
        for y in range(y0, y1):
            base = y * self.w * 3
            for x in range(x0, x1):
                i = base + x * 3
                if alpha >= 255:
                    self.buf[i] = color[0]
                    self.buf[i + 1] = color[1]
                    self.buf[i + 2] = color[2]
                else:
                    a = alpha / 255.0
                    self.buf[i] = int(color[0] * a + self.buf[i] * (1 - a))
                    self.buf[i + 1] = int(color[1] * a + self.buf[i + 1] * (1 - a))
                    self.buf[i + 2] = int(color[2] * a + self.buf[i + 2] * (1 - a))

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        if rx <= 0 or ry <= 0:
            return
        x0 = max(0, int(cx - rx))
        x1 = min(self.w - 1, int(cx + rx))
        y0 = max(0, int(cy - ry))
        y1 = min(self.h - 1, int(cy + ry))
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            dx = math.sqrt(max(0.0, 1.0 - dy * dy)) * rx
            xa = max(x0, int(cx - dx))
            xb = min(x1, int(cx + dx))
            for x in range(xa, xb + 1):
                self.px(x, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def rrect(self, x0, y0, x1, y1, r, color, alpha=255):
        r = min(r, (x1 - x0) // 2, (y1 - y0) // 2)
        self.rect(x0 + r, y0, x1 - r, y1, color, alpha)
        self.rect(x0, y0 + r, x1, y1 - r, color, alpha)
        self.circle(x0 + r, y0 + r, r, color, alpha)
        self.circle(x1 - r, y0 + r, r, color, alpha)
        self.circle(x0 + r, y1 - r, r, color, alpha)
        self.circle(x1 - r, y1 - r, r, color, alpha)

    def poly(self, points, color, alpha=255):
        """Scanline fill of a simple polygon."""
        if len(points) < 3:
            return
        ys = [p[1] for p in points]
        y0 = max(0, int(min(ys)))
        y1 = min(self.h - 1, int(max(ys)))
        n = len(points)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x0, yy0 = points[i]
                x1, yy1 = points[(i + 1) % n]
                if (yy0 <= y < yy1) or (yy1 <= y < yy0):
                    t = (y - yy0) / (yy1 - yy0)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = max(0, int(xs[k]))
                xb = min(self.w - 1, int(xs[k + 1]))
                for x in range(xa, xb + 1):
                    self.px(x, y, color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=255):
        """Thick line drawn as a chain of circles."""
        dx = x1 - x0
        dy = y1 - y0
        steps = int(max(abs(dx), abs(dy))) + 1
        r = max(1, width // 2)
        for s in range(steps + 1):
            t = s / steps
            self.circle(int(x0 + dx * t), int(y0 + dy * t), r, color, alpha)

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=255):
        """An arc of an ellipse (angles in radians, y down)."""
        steps = max(8, int(abs(a1 - a0) * r / 3))
        prev = None
        for s in range(steps + 1):
            a = a0 + (a1 - a0) * s / steps
            p = (int(cx + math.cos(a) * r), int(cy + math.sin(a) * r))
            if prev is not None:
                self.line(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p


def shade(color, f):
    """Scale a color toward black (f < 1) or white (f > 1)."""
    return tuple(max(0, min(255, int(c * f))) for c in color)


def mix(c1, c2, t):
    return tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))


# ---------------------------------------------------------------- PNG writer

def _chunk(kind, data):
    out = struct.pack(">I", len(data)) + kind + data
    out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return out


def write_png(path, canvas):
    w, h = canvas.w, canvas.h
    raw = bytearray()
    for y in range(h):
        raw.append(0)  # filter: none
        raw += canvas.buf[y * w * 3:(y + 1) * w * 3]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n"
    data += _chunk(b"IHDR", ihdr)
    data += _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    data += _chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(data)
    os.chmod(path, 0o644)
    return len(data)


# ---------------------------------------------------------------- the scene

# Palette
WALL_TOP = (13, 34, 51)
WALL_BOT = (24, 60, 79)
FRAME = (8, 20, 30)
BULB = (255, 214, 138)
GLOW = (255, 205, 120)
SHELF = (158, 180, 192)
SHELF_EDGE = (110, 134, 148)
WHITE = (244, 247, 245)
CREAM = (250, 240, 214)


def draw_background(c, rng):
    # Back wall: vertical gradient, cold at the top, a little warmer low.
    for y in range(H):
        t = y / (H - 1)
        col = mix(WALL_TOP, WALL_BOT, t)
        c.rect(0, y, W, y + 1, col)
    # Fridge door frame: dark strips left, right and top, so the whole
    # frame reads as "looking into the fridge".
    c.rect(0, 0, 46, H, FRAME)
    c.rect(W - 46, 0, W, H, FRAME)
    c.rect(0, 0, W, 34, FRAME)
    # Condensation dots on the back wall, faint and fixed-seeded.
    for _ in range(220):
        x = rng.randint(60, W - 60)
        y = rng.randint(50, H - 60)
        r = rng.randint(1, 3)
        c.circle(x, y, r, (200, 225, 235), alpha=rng.randint(8, 22))


def draw_bulb(c):
    # Warm bulb at top centre, halo then fixture then the bulb itself.
    for r, a in ((150, 14), (110, 20), (75, 30), (48, 48)):
        c.circle(512, 92, r, GLOW, alpha=a)
    # Light cone washing down over the meeting.
    c.poly([(470, 100), (554, 100), (760, 660), (264, 660)], GLOW, alpha=16)
    c.rrect(478, 58, 546, 84, 8, (90, 96, 104))
    c.circle(512, 96, 22, BULB)
    c.circle(512, 96, 13, (255, 236, 180))


def draw_clock(c):
    # Small round clock on the back wall: hands at 3 o'clock, tick
    # marks only, no digits. The time is part of the joke, not a label.
    cx, cy, r = 884, 150, 46
    c.circle(cx, cy, r + 5, (20, 44, 62))
    c.circle(cx, cy, r, (238, 240, 232))
    for k in range(12):
        a = math.pi * 2 * k / 12 - math.pi / 2
        long_tick = k % 3 == 0
        r0 = r - (12 if long_tick else 7)
        c.line(int(cx + math.cos(a) * r0), int(cy + math.sin(a) * r0),
               int(cx + math.cos(a) * (r - 3)), int(cy + math.sin(a) * (r - 3)),
               3 if long_tick else 2, (40, 52, 64))
    # Minute hand straight up, hour hand pointing right: 3:00.
    c.line(cx, cy, cx, cy - r + 12, 4, (30, 40, 52))
    c.line(cx, cy, cx + r - 16, cy, 5, (30, 40, 52))
    c.circle(cx, cy, 5, (30, 40, 52))


def draw_shelf(c, y):
    c.rrect(46, y, W - 46, y + 16, 6, SHELF)
    c.rect(46, y + 12, W - 46, y + 16, SHELF_EDGE)


def draw_top_shelf_props(c):
    # Background props, kept dark and muted so the middle shelf owns
    # the frame. One little jam jar is asleep (closed eyes).
    # Jam jar.
    c.rrect(180, 216, 252, 300, 12, (122, 52, 52))
    c.rrect(192, 200, 240, 218, 6, (150, 150, 150))
    # Tall green bottle.
    c.poly([(330, 300), (330, 210), (344, 178), (360, 178), (374, 210),
            (374, 300)], (38, 92, 58))
    c.rrect(342, 166, 362, 180, 4, (90, 70, 50))
    # Egg carton.
    c.rrect(440, 252, 580, 300, 8, (168, 158, 138))
    for x in (470, 510, 550):
        c.circle(x, 252, 14, (196, 188, 168))
    # Amber bottle.
    c.poly([(640, 300), (640, 216), (652, 184), (668, 184), (680, 216),
            (680, 300)], (150, 96, 36))
    c.rrect(650, 172, 670, 186, 4, (70, 60, 50))
    # Sleepy little jar, eyes shut.
    c.rrect(760, 238, 824, 300, 12, (150, 110, 52))
    c.rrect(772, 224, 812, 240, 6, (150, 150, 150))
    c.arc(778, 272, 7, math.pi * 1.15, math.pi * 1.85, 3, (60, 44, 30))
    c.arc(802, 272, 7, math.pi * 1.15, math.pi * 1.85, 3, (60, 44, 30))


# ---------------------------------------------------------------- faces

def eyes(c, x, y, dx, dy, r=9, look=(0, 0), color=(255, 255, 255)):
    """Two eyes looking in direction `look` (pixels of pupil offset)."""
    for ex in (x - dx, x + dx):
        c.ellipse(ex, y, r, r + 1, color)
        c.circle(ex + look[0], y + look[1], r // 2 + 1, (28, 30, 34))


def brows_angry(c, x, y, dx):
    c.line(x - dx - 10, y - 14, x - dx + 10, y - 6, 4, (30, 30, 34))
    c.line(x + dx - 10, y - 6, x + dx + 10, y - 14, 4, (30, 30, 34))


def brows_worried(c, x, y, dx):
    c.line(x - dx - 10, y - 8, x - dx + 10, y - 15, 4, (30, 30, 34))
    c.line(x + dx - 10, y - 15, x + dx + 10, y - 8, 4, (30, 30, 34))


def mouth_flat(c, x, y, w=16):
    c.line(x - w, y, x + w, y, 4, (30, 30, 34))


def mouth_open(c, x, y, rx=9, ry=12):
    c.ellipse(x, y, rx, ry, (52, 22, 24))


def mouth_smile(c, x, y, r=10):
    c.arc(x, y - 4, r, math.pi * 0.15, math.pi * 0.85, 4, (30, 30, 34))


# ---------------------------------------------------------------- the milk on guard

def draw_milk_guard(c):
    # Soft shadow on the shelf.
    c.ellipse(150, 646, 62, 10, (10, 26, 38), alpha=90)
    # Body: a tall carton, slightly tapered, standing at attention.
    c.poly([(118, 640), (124, 452), (176, 452), (182, 640)], WHITE)
    # Gable top and cap.
    c.poly([(124, 452), (138, 428), (162, 428), (176, 452)], (226, 234, 236))
    c.rrect(138, 412, 162, 430, 4, (46, 110, 180))
    # Red band with the milk's "uniform" stripe.
    c.poly([(121, 560), (179, 560), (180, 592), (120, 592)], (198, 52, 52))
    # Helmet: a little steel bowl worn on the cap.
    c.ellipse(150, 414, 30, 18, (168, 176, 184))
    c.rect(120, 406, 180, 416, (168, 176, 184))
    c.circle(150, 400, 5, (226, 232, 238))
    # Stern face: eyes fixed on the door, brows angled down.
    eyes(c, 150, 516, 17, 0, r=9, look=(3, 0))
    brows_angry(c, 150, 516, 17)
    mouth_flat(c, 150, 556, w=14)
    # Left arm holds the toothpick spear, planted on the shelf and
    # leaning out so it reads at thumbnail size.
    c.line(124, 540, 104, 576, 9, WHITE)
    c.line(108, 576, 84, 656, 6, (214, 190, 130))
    c.line(108, 576, 132, 452, 6, (214, 190, 130))
    c.poly([(132, 452), (118, 486), (146, 486)], (240, 220, 160))
    # Right arm holds a jar-lid shield.
    c.line(176, 540, 198, 574, 9, WHITE)
    c.circle(204, 584, 24, (150, 158, 166))
    c.circle(204, 584, 16, (196, 202, 208))
    c.circle(204, 584, 5, (120, 128, 136))
    # Feet at attention.
    c.ellipse(132, 640, 16, 8, (40, 44, 52))
    c.ellipse(168, 640, 16, 8, (40, 44, 52))


# ---------------------------------------------------------------- the leftovers' meeting

def draw_meeting(c):
    # The table: a big white plate on the shelf, seen from just above.
    c.ellipse(512, 612, 168, 30, (210, 216, 222))
    c.ellipse(512, 608, 158, 26, (246, 248, 250))
    c.ellipse(512, 608, 118, 17, (228, 232, 236))

    # Takeout box, left, flaps open, listening hard.
    c.rrect(300, 566, 388, 640, 8, WHITE)
    c.poly([(300, 566), (318, 540), (344, 566)], (232, 236, 238))
    c.poly([(388, 566), (370, 540), (344, 566)], (232, 236, 238))
    c.rect(300, 596, 388, 612, (198, 52, 52))
    eyes(c, 344, 584, 16, 0, r=8, look=(4, 1))
    mouth_smile(c, 344, 606, r=8)

    # Foil bowl, left-centre, a shiny dome with a face, sitting on
    # the shelf (a dome, not a ball: its flat side is the shelf, so
    # build it from arc points that never dip below the shelf line).
    dome = [(440 + int(46 * math.cos(math.radians(a))),
             640 - int(40 * math.sin(math.radians(a))))
            for a in range(0, 181, 6)]
    c.poly(dome, (206, 212, 218))
    c.ellipse(440, 630, 34, 20, (226, 232, 236))
    eyes(c, 440, 612, 15, 0, r=7, look=(4, 0))
    mouth_smile(c, 440, 626, r=7)

    # Pickle jar, right-centre: green glass, pickles inside, in on it.
    c.rrect(592, 556, 660, 640, 12, (86, 140, 74), alpha=235)
    c.rrect(606, 540, 646, 558, 6, (190, 170, 60))
    for x, h in ((610, 66), (626, 74), (642, 62)):
        c.rrect(x, 640 - h, x + 12, 640, 5, (52, 104, 44))
    eyes(c, 626, 590, 14, 0, r=8, look=(-4, 0))
    mouth_smile(c, 626, 610, r=8)

    # Ketchup bottle, right, leaning in to hear better.
    c.poly([(694, 640), (698, 580), (706, 560), (722, 560), (730, 580),
            (734, 640)], (186, 44, 44))
    c.rrect(706, 544, 722, 562, 4, (240, 240, 240))
    c.ellipse(714, 600, 20, 26, (240, 238, 234))
    eyes(c, 714, 596, 9, 0, r=6, look=(-3, 0))
    mouth_smile(c, 714, 612, r=6)

    # The chairman: a little tub standing ON the plate, arms thrown
    # wide, running the meeting.
    c.ellipse(512, 588, 34, 7, (10, 26, 38), alpha=70)
    c.rrect(482, 520, 542, 584, 10, (72, 148, 168))
    c.rrect(478, 510, 546, 524, 6, (46, 110, 140))
    c.line(484, 540, 462, 508, 8, (72, 148, 168))
    c.line(540, 540, 562, 508, 8, (72, 148, 168))
    eyes(c, 512, 550, 13, 0, r=8, look=(0, -2))
    mouth_open(c, 512, 572, rx=8, ry=11)


# ---------------------------------------------------------------- the cake that was never touched

def draw_cake(c):
    # Plate and shadow on the bottom shelf.
    c.ellipse(790, 924, 150, 12, (10, 26, 38), alpha=90)
    c.ellipse(790, 906, 148, 24, (210, 216, 222))
    c.ellipse(790, 902, 138, 20, (246, 248, 250))
    # The cake: pink frosting, white top, cherry on top.
    c.rrect(706, 812, 874, 902, 14, (244, 168, 184))
    c.ellipse(790, 812, 84, 20, (252, 226, 228))
    for x in (724, 756, 790, 824, 856):
        c.circle(x, 830, 9, (244, 168, 184))
    # The missing slice: a wedge cut out of the right side, showing
    # the darker sponge inside -- and the slice itself, slid aside
    # on the plate, mid-escape.
    c.poly([(874, 812), (874, 902), (800, 902), (800, 830)], (196, 120, 100))
    c.poly([(800, 830), (874, 812), (874, 840)], (222, 150, 126))
    c.poly([(886, 906), (936, 906), (928, 862), (896, 862)], (244, 168, 184))
    c.poly([(886, 906), (896, 862), (906, 862)], (196, 120, 100))
    c.circle(912, 856, 6, (214, 48, 48))
    # Cherry on top.
    c.circle(790, 792, 12, (214, 48, 48))
    c.circle(786, 788, 4, (255, 120, 120))
    c.line(790, 782, 802, 766, 3, (60, 120, 60))
    # The cake's face: eyes sliding sideways, worried brows, a small
    # nervous mouth -- and a sweat drop. Who, me? Never touched.
    eyes(c, 756, 862, 20, 0, r=10, look=(-6, 0))
    brows_worried(c, 756, 862, 20)
    c.arc(756, 892, 9, math.pi * 1.15, math.pi * 1.85, 4, (30, 30, 34))
    c.ellipse(866, 830, 6, 9, (150, 200, 235))
    # Crumbs leading away from the missing slice.
    for x, y, r in ((700, 918, 3), (676, 924, 2), (948, 920, 3),
                    (966, 926, 2), (880, 930, 2)):
        c.circle(x, y, r, (214, 150, 130))
    # The fork, abandoned next to the plate.
    c.line(640, 872, 640, 922, 5, (190, 196, 202))
    c.line(632, 872, 632, 846, 4, (190, 196, 202))
    c.line(640, 872, 640, 846, 4, (190, 196, 202))
    c.line(648, 872, 648, 846, 4, (190, 196, 202))


def draw_vignette(c):
    # Darken the corners a touch so the lit middle shelf holds the eye.
    for cx, cy in ((0, 0), (W, 0), (0, H), (W, H)):
        for r, a in ((420, 10), (320, 14), (220, 18)):
            c.circle(cx, cy, r, (6, 16, 26), alpha=a)
    c.rect(0, 0, W, 10, FRAME, alpha=110)
    c.rect(0, H - 10, W, H, FRAME, alpha=110)


# ---------------------------------------------------------------- entry point

def build():
    rng = random.Random(SEED)
    c = Canvas(W, H, WALL_TOP)
    draw_background(c, rng)
    draw_bulb(c)
    draw_clock(c)
    draw_top_shelf_props(c)
    draw_shelf(c, 300)
    draw_milk_guard(c)
    draw_meeting(c)
    draw_shelf(c, 640)
    draw_cake(c)
    draw_shelf(c, 920)
    draw_vignette(c)
    return c


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, OUT_NAME)
    canvas = build()
    size = write_png(path, canvas)
    print("wrote %s (%d bytes, %dx%d)" % (path, size, W, H))
    if size > 1048576:
        print("ERROR: image over the 1 MiB gate", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Pedal-Powered Night Shift.

A giant sleepy penguin pedals a stationary bicycle on the shore. A golden
belt runs from his chainring across to the pulley of a truly tiny
lighthouse, so its lamp only shines because he keeps pedalling all night
for the little boats asleep on the sea.

Stdlib only: a small scanline rasterizer, supersampled 2x, PNG via zlib.
Writes entry.png into $MAKEFUN_OUTPUT_DIR (fallback /output).
"""
import math
import os
import struct
import zlib

S = 2                 # supersample factor
W = H = 1024 * S      # internal canvas; downscaled to 1024x1024

buf = bytearray(W * H * 3)


def _blend(x, y, color, alpha):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        if alpha >= 255:
            buf[i], buf[i + 1], buf[i + 2] = color
        elif alpha > 0:
            a = alpha / 255.0
            buf[i] = int(buf[i] * (1 - a) + color[0] * a)
            buf[i + 1] = int(buf[i + 1] * (1 - a) + color[1] * a)
            buf[i + 2] = int(buf[i + 2] * (1 - a) + color[2] * a)


def _span(y, x0, x1, color, alpha):
    if y < 0 or y >= H:
        return
    x0 = max(0, int(x0))
    x1 = min(W - 1, int(x1))
    if x1 < x0:
        return
    if alpha >= 255:
        row = bytes(color) * (x1 - x0 + 1)
        i = (y * W + x0) * 3
        buf[i:i + len(row)] = row
    else:
        for x in range(x0, x1 + 1):
            _blend(x, y, color, alpha)


def vgrad(y0, y1, top, bottom):
    """Vertical gradient band across the full width (1024-space y)."""
    y0, y1 = int(y0 * S), int(y1 * S)
    for y in range(max(0, y0), min(H, y1)):
        t = (y - y0) / max(1, (y1 - y0))
        c = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        row = bytes(c) * W
        i = y * W * 3
        buf[i:i + len(row)] = row


def poly(points, color, alpha=255):
    """Scanline polygon fill. Points in 1024-space."""
    pts = [(x * S, y * S) for x, y in points]
    ys = [p[1] for p in pts]
    y_lo, y_hi = int(min(ys)), int(max(ys))
    n = len(pts)
    for y in range(max(0, y_lo), min(H - 1, y_hi) + 1):
        yc = y + 0.5
        xs = []
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= yc < y2) or (y2 <= yc < y1):
                xs.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(y, xs[i], xs[i + 1], color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=255, rot=0.0):
    pts = []
    ca, sa = math.cos(rot), math.sin(rot)
    for i in range(72):
        t = 2 * math.pi * i / 72
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
    poly(pts, color, alpha)


def circle(cx, cy, r, color, alpha=255):
    ellipse(cx, cy, r, r, color, alpha)


def ring(cx, cy, r, width, color, alpha=255):
    cx, cy, r, width = cx * S, cy * S, r * S, width * S
    ri = max(0.0, r - width)
    for y in range(int(cy - r), int(cy + r) + 1):
        dy = y + 0.5 - cy
        if abs(dy) >= r:
            continue
        xo = math.sqrt(r * r - dy * dy)
        if abs(dy) < ri:
            xi = math.sqrt(ri * ri - dy * dy)
            _span(y, cx - xo, cx - xi, color, alpha)
            _span(y, cx + xi, cx + xo, color, alpha)
        else:
            _span(y, cx - xo, cx + xo, color, alpha)


def line(x1, y1, x2, y2, width, color, alpha=255):
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length * width / 2, dx / length * width / 2
    poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
          (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color, alpha)
    circle(x1, y1, width / 2, color, alpha)
    circle(x2, y2, width / 2, color, alpha)


def arc(cx, cy, r, a0, a1, width, color, alpha=255):
    steps = max(8, int(abs(a1 - a0) / 3))
    prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + r * math.cos(a), cy + r * math.sin(a))
        if prev:
            line(prev[0], prev[1], p[0], p[1], width, color, alpha)
        prev = p


def _bez(p0, p1, p2, p3, t):
    mt = 1 - t
    return (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
            + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
            mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
            + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])


def bezier(p0, p1, p2, p3, width, color, alpha=255):
    prev = p0
    for i in range(1, 33):
        p = _bez(p0, p1, p2, p3, i / 32)
        line(prev[0], prev[1], p[0], p[1], width, color, alpha)
        prev = p


def tapered_bezier(p0, p1, p2, p3, w0, w1, color, alpha=255):
    """Smooth ribbon stroke whose width eases from w0 to w1 (scarf tails)."""
    for i in range(49):
        t = i / 48
        x, y = _bez(p0, p1, p2, p3, t)
        w = w0 + (w1 - w0) * (t * t * (3 - 2 * t))
        circle(x, y, w / 2, color, alpha)


def glow(cx, cy, r, color, max_alpha, ry_scale=1.0):
    """Per-pixel radial glow with a smooth (1-t)^2 falloff: no banding."""
    cx, cy, r = cx * S, cy * S, r * S
    ry = r * ry_scale
    x0, x1 = max(0, int(cx - r)), min(W - 1, int(cx + r))
    y0, y1 = max(0, int(cy - ry)), min(H - 1, int(cy + ry))
    for y in range(y0, y1 + 1):
        dy = (y - cy) / ry
        dy2 = dy * dy
        if dy2 >= 1:
            continue
        row_i = y * W * 3
        for x in range(x0, x1 + 1):
            dx = (x - cx) / r
            t = dx * dx + dy2
            if t >= 1:
                continue
            a = max_alpha * (1 - t) * (1 - t)
            if a < 1:
                continue
            i = row_i + x * 3
            f = a / 255.0
            buf[i] = int(buf[i] * (1 - f) + color[0] * f)
            buf[i + 1] = int(buf[i + 1] * (1 - f) + color[1] * f)
            buf[i + 2] = int(buf[i + 2] * (1 - f) + color[2] * f)


def beam(lamp, top_pt, bot_pt, color, max_alpha):
    """Light-beam triangle, alpha fading smoothly away from the lamp."""
    lx, ly = lamp[0] * S, lamp[1] * S
    pts = [(lamp[0] * S, lamp[1] * S),
           (top_pt[0] * S, top_pt[1] * S),
           (bot_pt[0] * S, bot_pt[1] * S)]
    reach = math.hypot(top_pt[0] - lamp[0], top_pt[1] - lamp[1]) * S
    y_lo = int(min(p[1] for p in pts))
    y_hi = int(max(p[1] for p in pts))
    for y in range(max(0, y_lo), min(H - 1, y_hi) + 1):
        yc = y + 0.5
        xs = []
        for i in range(3):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % 3]
            if (y1 <= yc < y2) or (y2 <= yc < y1):
                xs.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
        if len(xs) < 2:
            continue
        xa, xb = int(min(xs)), int(max(xs))
        for x in range(max(0, xa), min(W - 1, xb) + 1):
            d = math.hypot(x - lx, y - ly) / reach
            a = max_alpha * max(0.0, 1 - d) ** 0.7
            if a >= 1:
                _blend(x, y, color, int(a))


# ---------------------------------------------------------------- palette
NAVY_TOP = (7, 17, 40)
NAVY_HOR = (30, 64, 104)
SEA_TOP = (17, 84, 104)
SEA_BOT = (6, 36, 56)
GOLD = (255, 216, 110)
GOLD_DEEP = (242, 176, 58)
CREAM = (255, 244, 216)
RED = (232, 64, 54)
RED_DARK = (186, 44, 42)
PENGUIN = (20, 30, 46)
PENGUIN_LT = (42, 58, 78)
ORANGE = (248, 148, 52)
ROCK = (36, 50, 70)
ROCK_LT = (56, 76, 100)
WOOD = (128, 86, 54)
TEAL = (36, 172, 182)
INK = (10, 16, 28)


def star(x, y, r, alpha=200):
    poly([(x, y - r), (x + r * 0.32, y - r * 0.32), (x + r, y),
          (x + r * 0.32, y + r * 0.32), (x, y + r),
          (x - r * 0.32, y + r * 0.32), (x - r, y),
          (x - r * 0.32, y - r * 0.32)], CREAM, alpha)


def boat(cx, cy, scale, hull, flip=False):
    """One little boat asleep in the beam: sail draped like a blanket."""
    f = -1 if flip else 1
    s = scale
    ellipse(cx, cy + 40 * s, 52 * s, 7 * s, GOLD, 130)
    line(cx, cy - 6 * s, cx, cy - 104 * s, 8 * s, WOOD)
    poly([(cx + 5 * f * s, cy - 100 * s), (cx + 64 * f * s, cy - 14 * s),
          (cx + 5 * f * s, cy - 12 * s)], CREAM)
    poly([(cx - 5 * f * s, cy - 92 * s), (cx - 44 * f * s, cy - 12 * s),
          (cx - 5 * f * s, cy - 12 * s)], (236, 218, 184))
    poly([(cx, cy - 104 * s), (cx + 28 * f * s, cy - 95 * s),
          (cx, cy - 88 * s)], RED)
    poly([(cx - 72 * s, cy - 14 * s), (cx + 72 * s, cy - 14 * s),
          (cx + 48 * s, cy + 28 * s), (cx - 48 * s, cy + 28 * s)], hull)
    poly([(cx - 72 * s, cy - 14 * s), (cx + 72 * s, cy - 14 * s),
          (cx + 68 * s, cy - 2 * s), (cx - 68 * s, cy - 2 * s)], CREAM)
    arc(cx + 28 * f * s, cy + 2 * s, 14 * s, 15, 165, 6 * s, INK)
    circle(cx + 50 * f * s, cy + 13 * s, 8 * s, (240, 150, 130), 170)


def draw():
    # ---- sky & sea ------------------------------------------------------
    vgrad(0, 700, NAVY_TOP, NAVY_HOR)
    vgrad(700, 1024, SEA_TOP, SEA_BOT)

    seed = 987654
    for _ in range(80):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        y = seed % 620
        if x < 620 and y > 90:            # keep the penguin's sky clean
            continue
        star(x, y, 2 + seed % 3, 110 + seed % 110)
    star(905, 105, 11, 235)
    star(650, 80, 9, 220)
    star(70, 90, 9, 220)

    # small sleepy crescent, top-right, clear of the hero
    circle(952, 210, 32, CREAM)
    arc(952, 206, 13, 18, 162, 5, (150, 132, 96))

    # smooth pale halo so the dark giant reads against the navy
    glow(330, 500, 460, (140, 185, 228), 74, ry_scale=1.12)

    # ---- shore (left) + tiny island (right) ------------------------------
    poly([(0, 1024), (0, 800), (180, 768), (430, 782), (600, 840),
          (640, 1024)], ROCK)
    poly([(0, 800), (180, 768), (430, 782), (600, 840), (520, 905),
          (200, 925), (0, 900)], ROCK_LT)
    # island knoll the tiny lighthouse stands on
    poly([(692, 780), (892, 780), (852, 872), (732, 872)], ROCK)
    ellipse(792, 792, 118, 62, ROCK)
    ellipse(792, 772, 104, 46, ROCK_LT)
    for x, y, w in ((700, 822, 40), (888, 828, 44), (792, 856, 52)):
        ellipse(x, y, w, 7, (190, 225, 230), 110)

    # ---- TINY lighthouse --------------------------------------------------
    tx, top_y, bot_y = 792, 512, 756          # tower only 270 tall
    def half(y):
        return 30 + (y - top_y) / (bot_y - top_y) * 14
    for y0, y1, c in ((512, 574, RED), (574, 636, CREAM),
                       (636, 698, RED), (698, 756, CREAM)):
        poly([(tx - half(y0), y0), (tx + half(y0), y0),
              (tx + half(y1), y1), (tx - half(y1), y1)], c)
    poly([(tx + 8, top_y), (tx + half(top_y), top_y),
          (tx + half(bot_y), bot_y), (tx + 12, bot_y)], GOLD, 30)
    poly([(tx - half(top_y), top_y), (tx - 12, top_y),
          (tx - 16, bot_y), (tx - half(bot_y), bot_y)], INK, 34)
    circle(tx, 605, 13, INK)
    circle(tx, 605, 9, GOLD)
    poly([(tx - 16, 756), (tx - 16, 712), (tx, 696), (tx + 16, 712),
          (tx + 16, 756)], (74, 48, 40))
    # gallery + lamp room + roof
    poly([(tx - 48, 512), (tx + 48, 512), (tx + 42, 496), (tx - 42, 496)],
         (38, 52, 72))
    poly([(tx - 34, 496), (tx + 34, 496), (tx + 30, 438), (tx - 30, 438)],
         (52, 66, 88))
    poly([(tx - 26, 490), (tx + 26, 490), (tx + 23, 444), (tx - 23, 444)],
         GOLD)
    lamp = (tx, 467)
    circle(lamp[0], lamp[1], 17, (255, 248, 220))
    line(tx, 444, tx, 490, 5, (52, 66, 88))
    poly([(tx - 42, 440), (tx + 42, 440), (tx, 388)], RED_DARK)
    poly([(tx, 388), (tx + 42, 440), (tx + 12, 440)], RED)
    circle(tx, 382, 7, GOLD)

    # beam: one bold smooth triangle down to the sleeping boat
    beam(lamp, (1024, 600), (1024, 1024), GOLD, 118)
    glow(lamp[0], lamp[1], 150, GOLD, 120)
    circle(lamp[0], lamp[1], 15, (255, 250, 226))

    # ---- golden belt: chainring -> lamp pulley ----------------------------
    crank = (375, 858)
    pulley = (738, 467)
    for (x1, y1), (x2, y2) in (((408, 836), (760, 452)),
                               ((344, 824), (716, 438))):
        line(x1, y1, x2, y2, 19, INK)          # dark outline = contrast
        line(x1, y1, x2, y2, 12, GOLD_DEEP)
        line(x1, y1, x2, y2, 5, GOLD)
    ring(pulley[0], pulley[1], 31, 13, GOLD_DEEP)
    circle(pulley[0], pulley[1], 8, (52, 66, 88))
    for ang in (30, 120, 210, 300):
        a = math.radians(ang)
        line(pulley[0], pulley[1],
             pulley[0] + 24 * math.cos(a), pulley[1] + 24 * math.sin(a),
             6, GOLD_DEEP)

    # ---- bicycle (big, chunky, thumbnail-first) ---------------------------
    rear, front = (190, 852), (552, 852)
    seat, head_tube = (318, 712), (532, 708)
    poly([(104, 972), (286, 972), (260, 928), (130, 928)], WOOD)
    line(rear[0], rear[1], 134, 950, 13, (52, 66, 88))
    line(rear[0], rear[1], 252, 950, 13, (52, 66, 88))
    for hub in (rear, front):
        ring(hub[0], hub[1], 108, 20, INK)
        ring(hub[0], hub[1], 90, 7, CREAM)
        for k in range(6):
            a = math.radians(k * 60 + 15)
            line(hub[0], hub[1], hub[0] + 86 * math.cos(a),
                 hub[1] + 86 * math.sin(a), 5, (180, 198, 214), 210)
        circle(hub[0], hub[1], 14, GOLD_DEEP)
    frame = TEAL
    line(rear[0], rear[1], seat[0], seat[1], 17, frame)
    line(seat[0], seat[1], head_tube[0], head_tube[1], 17, frame)
    line(head_tube[0], head_tube[1], crank[0], crank[1], 17, frame)
    line(seat[0], seat[1], crank[0], crank[1], 17, frame)
    line(rear[0], rear[1], crank[0], crank[1], 14, frame)
    line(head_tube[0], head_tube[1], front[0], front[1], 14, frame)
    ring(crank[0], crank[1], 48, 17, GOLD_DEEP)
    ring(crank[0], crank[1], 48, 6, GOLD)
    pedal_up, pedal_dn = (438, 798), (312, 918)
    line(crank[0], crank[1], pedal_up[0], pedal_up[1], 12, (52, 66, 88))
    line(crank[0], crank[1], pedal_dn[0], pedal_dn[1], 12, (52, 66, 88))
    ellipse(seat[0] - 6, seat[1] - 10, 48, 17, (96, 62, 44))
    line(head_tube[0], head_tube[1], 518, 664, 13, (52, 66, 88))
    bezier((518, 664), (552, 646), (578, 664), (568, 696), 12, INK)
    circle(568, 698, 11, WOOD)

    # ---- GIANT penguin -----------------------------------------------------
    line(372, 716, pedal_up[0] - 10, pedal_up[1] - 16, 38, PENGUIN)
    line(296, 736, pedal_dn[0] - 8, pedal_dn[1] - 18, 38, PENGUIN)
    ellipse(pedal_up[0] + 10, pedal_up[1] - 8, 44, 17, ORANGE, rot=-0.12)
    ellipse(pedal_dn[0] + 10, pedal_dn[1] - 8, 44, 17, ORANGE, rot=0.08)
    line(pedal_up[0] - 30, pedal_up[1] + 11, pedal_up[0] + 30,
         pedal_up[1] + 11, 11, INK)
    line(pedal_dn[0] - 30, pedal_dn[1] + 11, pedal_dn[0] + 30,
         pedal_dn[1] + 11, 11, INK)

    poly([(196, 686), (108, 758), (208, 766)], PENGUIN)      # tail
    ellipse(332, 552, 192, 252, PENGUIN, rot=0.08)           # body
    circle(364, 306, 148, PENGUIN)                           # head
    arc(364, 306, 143, -56, 40, 12, GOLD, 170)               # rim light
    ellipse(376, 616, 116, 162, CREAM, rot=0.07)             # belly
    ellipse(392, 322, 102, 112, CREAM, rot=0.05)             # face
    line(386, 730, pedal_up[0] - 10, pedal_up[1] - 16, 36, PENGUIN)
    ellipse(pedal_up[0] + 10, pedal_up[1] - 8, 44, 17, ORANGE, rot=-0.12)
    line(pedal_up[0] - 30, pedal_up[1] + 11, pedal_up[0] + 30,
         pedal_up[1] + 11, 11, INK)

    # flipper stretched to the grip
    bezier((440, 540), (516, 580), (552, 628), (572, 688), 44, PENGUIN)
    ellipse(574, 694, 22, 17, PENGUIN, rot=0.5)
    bezier((518, 664), (552, 646), (578, 664), (568, 696), 12, INK)
    circle(568, 698, 11, WOOD)
    ellipse(262, 596, 36, 92, PENGUIN_LT, rot=0.34)          # far flipper

    # scarf: two smooth tapered tails streaming behind + snug band
    tapered_bezier((252, 452), (150, 420), (84, 446), (40, 402),
                   52, 20, RED)
    tapered_bezier((246, 486), (150, 500), (96, 538), (52, 522),
                   46, 18, RED_DARK)
    tapered_bezier((252, 452), (150, 420), (84, 446), (40, 402),
                   16, 7, (244, 116, 98))
    # fabric stripes + fringe so the tails read as a scarf, not sausages
    for x, y, dx, dy in ((120, 428, 6, 26), (172, 430, 4, 28),
                         (118, 512, 10, 24), (176, 498, 6, 26)):
        line(x, y, x + dx, y + dy, 9, RED_DARK, 200)
    bezier((262, 434), (330, 486), (420, 492), (472, 448), 44, RED)
    bezier((262, 424), (330, 472), (420, 478), (472, 438), 10,
           (244, 116, 98))
    circle(466, 456, 19, RED_DARK)

    # droopy nightcap, one smooth flop to the left
    poly([(300, 196), (214, 150), (138, 176), (122, 238), (176, 272),
          (262, 258), (306, 228)], (62, 96, 160))
    poly([(252, 282), (300, 176), (398, 140), (484, 216), (492, 276),
          (372, 258), (272, 296)], (62, 96, 160))
    poly([(214, 150), (300, 176), (272, 296), (176, 272), (138, 176)],
         (62, 96, 160))
    poly([(300, 176), (252, 282), (272, 296), (330, 236), (356, 164)],
         (48, 76, 130))
    star(408, 212, 15, 235)
    star(222, 206, 12, 235)
    line(288, 290, 486, 270, 38, CREAM)
    circle(132, 244, 34, CREAM)
    circle(120, 232, 14, (255, 252, 240))

    # sleepy face: one big closed eye, heavy lid, huge yawn
    arc(356, 318, 30, 18, 162, 11, INK)                      # closed eye
    arc(440, 312, 20, 18, 162, 9, INK)                       # far eye shut
    circle(322, 362, 20, (240, 150, 130), 150)               # cheek
    poly([(414, 338), (530, 366), (428, 380)], ORANGE)      # upper beak
    poly([(422, 390), (518, 380), (436, 424)], ORANGE)      # lower beak
    ellipse(458, 378, 34, 26, (96, 40, 44), rot=0.08)        # yawn
    ellipse(462, 392, 21, 11, (232, 120, 128), rot=0.08)

    for x, y, r in ((552, 330, 14), (592, 282, 20)):
        ring(x, y, r, 6, (200, 224, 242), 200)
        circle(x - r * 0.35, y - r * 0.35, r * 0.22, (230, 244, 252), 210)

    # ---- sleeping boats in the beam ---------------------------------------
    boat(908, 838, 0.92, (64, 110, 150))
    boat(852, 962, 0.66, RED_DARK, flip=True)


def downscale():
    """Box-downscale 2x -> 1024, with ordered +/-1 dither vs banding."""
    out = bytearray(1024 * 1024 * 3)
    bayer = ((0, 2), (3, 1))
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            j = o + 3 * x
            d = bayer[y & 1][x & 1] - 1          # -1, 0, 1, 2 -> shift
            for k in range(3):
                v = ((buf[i0 + k] + buf[i0 + 3 + k] + buf[i1 + k]
                      + buf[i1 + 3 + k]) >> 2) + (d if k == 2 else d >> 1)
                out[j + k] = 0 if v < 0 else 255 if v > 255 else v
    return bytes(out)


def write_png(path, rgb, w=1024, h=1024):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    draw()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), downscale())


if __name__ == "__main__":
    main()

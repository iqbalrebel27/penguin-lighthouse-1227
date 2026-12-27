#!/usr/bin/env python3
"""Pedal-Powered Night Shift.

A sleepy penguin pedals a stationary bicycle on the shore. A thick golden
belt runs from his chainring to the pulley beside the lamp of a small
red-and-white lighthouse, so the lamp only shines because he keeps
pedalling all night for the little boats asleep in its beam.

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
    y0, y1 = int(y0 * S), int(y1 * S)
    for y in range(max(0, y0), min(H, y1)):
        t = (y - y0) / max(1, (y1 - y0))
        c = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        row = bytes(c) * W
        i = y * W * 3
        buf[i:i + len(row)] = row


def poly(points, color, alpha=255):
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
    for i in range(49):
        t = i / 48
        x, y = _bez(p0, p1, p2, p3, t)
        w = w0 + (w1 - w0) * (t * t * (3 - 2 * t))
        circle(x, y, w / 2, color, alpha)


def glow(cx, cy, r, color, max_alpha, ry_scale=1.0):
    """Per-pixel radial glow, smooth (1-t)^2 falloff: no banding."""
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
    reach = max(math.hypot(top_pt[0] - lamp[0], top_pt[1] - lamp[1]),
                math.hypot(bot_pt[0] - lamp[0], bot_pt[1] - lamp[1])) * S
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
NAVY_HOR = (32, 68, 110)
SEA_TOP = (18, 88, 108)
SEA_BOT = (6, 36, 56)
GOLD = (255, 216, 110)
GOLD_DEEP = (242, 176, 58)
CREAM = (255, 244, 216)
RED = (232, 64, 54)
RED_DARK = (186, 44, 42)
PENGUIN = (20, 30, 46)
PENGUIN_LT = (46, 64, 86)
ORANGE = (248, 148, 52)
ROCK = (34, 48, 68)
ROCK_LT = (58, 80, 104)
WOOD = (128, 86, 54)
TEAL = (36, 172, 182)
INK = (10, 16, 28)


def star(x, y, r, alpha=200):
    poly([(x, y - r), (x + r * 0.32, y - r * 0.32), (x + r, y),
          (x + r * 0.32, y + r * 0.32), (x, y + r),
          (x - r * 0.32, y + r * 0.32), (x - r, y),
          (x - r * 0.32, y - r * 0.32)], CREAM, alpha)


def boat(cx, cy, scale, hull, flip=False):
    """One little boat asleep in the beam: sail draped like a blanket,
    closed eye on the hull. Bold shapes only, readable at 96px."""
    f = -1 if flip else 1
    s = scale
    ellipse(cx, cy + 44 * s, 58 * s, 8 * s, GOLD, 140)      # light pool
    line(cx, cy - 8 * s, cx, cy - 112 * s, 9 * s, WOOD)    # mast
    # blanket sail: big cream triangle with a scalloped hem
    poly([(cx + 6 * f * s, cy - 108 * s), (cx + 70 * f * s, cy - 16 * s),
          (cx + 6 * f * s, cy - 14 * s)], CREAM)
    poly([(cx - 6 * f * s, cy - 98 * s), (cx - 48 * f * s, cy - 14 * s),
          (cx - 6 * f * s, cy - 14 * s)], (236, 218, 184))
    for k in range(4):                                       # blanket hem
        circle(cx + (16 + 15 * k) * f * s, cy - 15 * s, 8 * s, CREAM)
    poly([(cx, cy - 112 * s), (cx + 30 * f * s, cy - 102 * s),
          (cx, cy - 94 * s)], RED)                           # pennant
    # hull
    poly([(cx - 78 * s, cy - 16 * s), (cx + 78 * s, cy - 16 * s),
          (cx + 52 * s, cy + 32 * s), (cx - 52 * s, cy + 32 * s)], hull)
    poly([(cx - 78 * s, cy - 16 * s), (cx + 78 * s, cy - 16 * s),
          (cx + 74 * s, cy - 2 * s), (cx - 74 * s, cy - 2 * s)], CREAM)
    arc(cx + 30 * f * s, cy + 4 * s, 15 * s, 15, 165, 7 * s, INK)
    circle(cx + 54 * f * s, cy + 15 * s, 9 * s, (240, 150, 130), 175)



def draw():
    # ---- sky & sea ------------------------------------------------------
    vgrad(0, 720, NAVY_TOP, NAVY_HOR)
    vgrad(720, 1024, SEA_TOP, SEA_BOT)

    seed = 987654
    for _ in range(70):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        y = seed % 600
        if x < 560 and y > 140:          # keep the penguin's sky clean
            continue
        if 600 < x < 860 and y > 160:    # and the lighthouse's
            continue
        star(x, y, 2 + seed % 3, 110 + seed % 110)
    star(905, 95, 11, 235)
    star(585, 75, 9, 220)

    # sleepy full moon, top-left, clear of both heroes
    glow(92, 102, 78, CREAM, 42)
    circle(92, 102, 32, CREAM)
    arc(92, 100, 13, 18, 162, 5, (150, 132, 96))
    circle(74, 116, 7, (240, 180, 150), 140)

    # pale halo so the dark penguin reads against the navy
    glow(295, 500, 400, (140, 185, 228), 66, ry_scale=1.1)

    # gentle sea sparkle (kept sparse: no clutter)
    for x, y, w in ((660, 880, 34), (920, 905, 40), (760, 975, 30),
                    (965, 975, 34), (620, 960, 26)):
        ellipse(x, y, w, 5, (170, 215, 225), 90)

    # ---- shore (left) + island (right) ------------------------------------
    poly([(0, 1024), (0, 892), (220, 852), (520, 876), (625, 940),
          (605, 1024)], ROCK)
    poly([(0, 892), (220, 852), (520, 876), (625, 940), (500, 968),
          (180, 962), (0, 946)], ROCK_LT)
    ellipse(730, 782, 158, 76, ROCK)                 # lighthouse island
    ellipse(730, 756, 142, 52, ROCK_LT)
    for x, y, w in ((600, 828, 44), (862, 834, 46), (730, 858, 56)):
        ellipse(x, y, w, 7, (190, 225, 230), 110)

    # ---- lighthouse: the anchor. Small next to the penguin, but a bold
    # red-and-white tower with a big lit lamp room, readable at 96px. ------
    tx, top_y, bot_y = 730, 400, 762
    def half(y):
        return 54 + (y - top_y) / (bot_y - top_y) * 20
    for y0, y1, c in ((400, 491, RED), (491, 582, CREAM),
                       (582, 673, RED), (673, 762, CREAM)):
        poly([(tx - half(y0), y0), (tx + half(y0), y0),
              (tx + half(y1), y1), (tx - half(y1), y1)], c)
    poly([(tx + 16, top_y), (tx + half(top_y), top_y),
          (tx + half(bot_y), bot_y), (tx + 20, bot_y)], GOLD, 34)
    poly([(tx - half(top_y), top_y), (tx - 18, top_y),
          (tx - 24, bot_y), (tx - half(bot_y), bot_y)], INK, 36)
    ring(tx, 536, 19, 7, INK)                        # lit window
    circle(tx, 536, 15, GOLD)
    poly([(tx - 23, 762), (tx - 23, 706), (tx, 686), (tx + 23, 706),
          (tx + 23, 762)], (74, 48, 40))             # door
    circle(tx + 12, 730, 4, GOLD)
    # gallery + big lamp room + roof
    poly([(tx - 82, 400), (tx + 82, 400), (tx + 74, 380), (tx - 74, 380)],
         (74, 92, 116))
    poly([(tx - 58, 380), (tx + 58, 380), (tx + 52, 292), (tx - 52, 292)],
         (52, 66, 88))
    poly([(tx - 47, 372), (tx + 47, 372), (tx + 42, 300), (tx - 42, 300)],
         GOLD)
    lamp = (tx, 336)
    circle(lamp[0], lamp[1], 33, (255, 248, 220))
    line(tx - 47, 336, tx + 47, 336, 6, (52, 66, 88))
    line(tx, 300, tx, 372, 6, (52, 66, 88))
    poly([(tx - 76, 296), (tx + 76, 296), (tx, 202)], RED_DARK)
    poly([(tx, 202), (tx + 76, 296), (tx + 20, 296)], RED)
    circle(tx, 194, 9, GOLD)

    # beam: one bold smooth triangle down to the sleeping boats
    beam(lamp, (1024, 560), (855, 1024), (255, 178, 44), 158)
    glow(lamp[0], lamp[1], 215, GOLD, 112)
    glow(905, 805, 190, GOLD, 46)
    circle(lamp[0], lamp[1], 30, (255, 250, 226))

    # ---- golden belt: chainring -> lamp pulley ----------------------------
    # The cause-and-effect spine of the joke: thick, dark-outlined,
    # unmissable even at 96px.
    crank = (330, 840)
    pulley = (648, 336)
    line(pulley[0], pulley[1], tx - 40, lamp[1], 14, (52, 66, 88))
    for (x1, y1), (x2, y2) in (((364, 861), (675, 354)),
                               ((296, 819), (621, 320))):
        line(x1, y1, x2, y2, 24, INK)
        line(x1, y1, x2, y2, 15, GOLD_DEEP)
        line(x1, y1, x2, y2, 6, GOLD)
    ring(pulley[0], pulley[1], 38, 16, GOLD_DEEP)
    ring(pulley[0], pulley[1], 38, 6, GOLD)
    for ang in (30, 120, 210, 300):
        a = math.radians(ang)
        line(pulley[0], pulley[1],
             pulley[0] + 28 * math.cos(a), pulley[1] + 28 * math.sin(a),
             7, GOLD_DEEP)
    circle(pulley[0], pulley[1], 10, (52, 66, 88))

    # ---- bicycle (chunky, thumbnail-first) --------------------------------
    rear, front = (175, 845), (500, 845)
    seat, head_tube = (300, 715), (485, 710)
    poly([(92, 968), (262, 968), (238, 926), (116, 926)], WOOD)
    line(rear[0], rear[1], 122, 946, 13, (52, 66, 88))
    line(rear[0], rear[1], 232, 946, 13, (52, 66, 88))
    for hub in (rear, front):
        ring(hub[0], hub[1], 94, 19, INK)
        ring(hub[0], hub[1], 78, 7, CREAM)
        for k in range(6):
            a = math.radians(k * 60 + 15)
            line(hub[0], hub[1], hub[0] + 74 * math.cos(a),
                 hub[1] + 74 * math.sin(a), 5, (180, 198, 214), 210)
        circle(hub[0], hub[1], 13, GOLD_DEEP)
    line(rear[0], rear[1], seat[0], seat[1], 16, TEAL)
    line(seat[0], seat[1], head_tube[0], head_tube[1], 16, TEAL)
    line(head_tube[0], head_tube[1], crank[0], crank[1], 16, TEAL)
    line(seat[0], seat[1], crank[0], crank[1], 16, TEAL)
    line(rear[0], rear[1], crank[0], crank[1], 13, TEAL)
    line(head_tube[0], head_tube[1], front[0], front[1], 13, TEAL)
    ring(crank[0], crank[1], 46, 17, GOLD_DEEP)
    ring(crank[0], crank[1], 46, 6, GOLD)
    pedal_up, pedal_dn = (392, 786), (268, 894)
    line(crank[0], crank[1], pedal_up[0], pedal_up[1], 12, (52, 66, 88))
    line(crank[0], crank[1], pedal_dn[0], pedal_dn[1], 12, (52, 66, 88))
    ellipse(seat[0] - 6, seat[1] - 10, 44, 16, (96, 62, 44))
    line(head_tube[0], head_tube[1], 472, 668, 13, (52, 66, 88))
    bezier((472, 668), (504, 652), (528, 670), (518, 700), 12, INK)
    circle(518, 702, 11, WOOD)

    # ---- penguin: big and expressive, but no longer swallowing the frame --
    line(330, 700, pedal_dn[0] - 6, pedal_dn[1] - 18, 36, PENGUIN)
    ellipse(pedal_dn[0] + 10, pedal_dn[1] - 8, 42, 16, ORANGE, rot=0.08)
    line(pedal_dn[0] - 28, pedal_dn[1] + 11, pedal_dn[0] + 28,
         pedal_dn[1] + 11, 11, INK)

    poly([(168, 660), (92, 726), (182, 736)], PENGUIN)      # tail
    ellipse(290, 545, 150, 202, PENGUIN, rot=0.06)           # body
    circle(320, 325, 112, PENGUIN)                           # head
    arc(320, 325, 108, -58, 38, 11, GOLD, 175)               # rim light
    ellipse(305, 602, 92, 132, CREAM, rot=0.06)              # belly
    ellipse(336, 342, 79, 87, CREAM, rot=0.04)               # face
    line(352, 706, pedal_up[0] - 8, pedal_up[1] - 16, 35, PENGUIN)
    ellipse(pedal_up[0] + 10, pedal_up[1] - 8, 42, 16, ORANGE, rot=-0.12)
    line(pedal_up[0] - 28, pedal_up[1] + 11, pedal_up[0] + 28,
         pedal_up[1] + 11, 11, INK)
    ellipse(208, 575, 30, 78, PENGUIN_LT, rot=0.32)          # far flipper

    # flipper stretched to the grip
    bezier((398, 522), (462, 566), (496, 618), (514, 688), 40, PENGUIN)
    ellipse(516, 694, 20, 16, PENGUIN, rot=0.5)
    bezier((472, 668), (504, 652), (528, 670), (518, 700), 12, INK)
    circle(518, 702, 11, WOOD)

    # scarf: one smooth tail streaming behind + snug band (ties to the
    # lighthouse red; no nightcap, that gag is saturated)
    tapered_bezier((228, 448), (148, 402), (88, 452), (40, 414),
                   46, 13, RED)
    tapered_bezier((228, 448), (148, 402), (88, 452), (40, 414),
                   14, 5, (244, 116, 98))
    for x, y, dx, dy in ((96, 428, 8, 24), (150, 420, 6, 26)):
        line(x, y, x + dx, y + dy, 8, RED_DARK, 200)
    bezier((232, 430), (300, 478), (382, 482), (428, 440), 40, RED)
    bezier((232, 421), (300, 466), (382, 470), (428, 431), 9,
           (244, 116, 98))
    circle(422, 448, 17, RED_DARK)

    # little head tuft instead of a hat
    for a0, a1 in ((-118, -64), (-96, -44), (-74, -26)):
        arc(322, 238, 30, a0, a1, 9, PENGUIN)

    # sleepy face turned toward the lamp: closed eyes, huge yawn
    arc(308, 332, 25, 18, 162, 10, INK)
    arc(380, 326, 17, 18, 162, 8, INK)
    circle(282, 372, 17, (240, 150, 130), 150)
    poly([(368, 348), (472, 374), (380, 388)], ORANGE)      # upper beak
    poly([(376, 396), (462, 388), (390, 428)], ORANGE)      # lower beak
    ellipse(412, 384, 30, 23, (96, 40, 44), rot=0.08)        # yawn
    ellipse(416, 397, 18, 10, (232, 120, 128), rot=0.08)

    for x, y, r in ((478, 292, 12), (512, 250, 17)):
        ring(x, y, r, 5, (200, 224, 242), 200)
        circle(x - r * 0.35, y - r * 0.35, r * 0.22, (230, 244, 252), 210)

    # warm light streaks on the water inside the beam
    for x, y, w in ((905, 872, 52), (945, 912, 44), (880, 918, 36),
                    (960, 862, 30)):
        ellipse(x, y, w, 5, GOLD, 75)

    # ---- sleeping boats in the beam ---------------------------------------
    boat(902, 802, 1.02, (64, 110, 150))
    boat(862, 948, 0.68, RED_DARK, flip=True)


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
            d = bayer[y & 1][x & 1] - 1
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

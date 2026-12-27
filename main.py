#!/usr/bin/env python3
"""Pedal-Powered Night Shift.

A very sleepy penguin pedals a stationary bicycle at the foot of a tiny
lighthouse. A golden belt runs from the rear wheel up to the lamp, so the
light only shines because he keeps pedalling all night for three little
boats asleep on the sea.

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
    for i in range(64):
        t = 2 * math.pi * i / 64
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
    poly(pts, color, alpha)


def circle(cx, cy, r, color, alpha=255):
    ellipse(cx, cy, r, r, color, alpha)


def ring(cx, cy, r, width, color, alpha=255):
    """Full annulus, row-span based."""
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
    """Thick line with round caps, as polygon + end circles."""
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length * width / 2, dx / length * width / 2
    poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
          (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color, alpha)
    circle(x1, y1, width / 2, color, alpha)
    circle(x2, y2, width / 2, color, alpha)


def arc(cx, cy, r, a0, a1, width, color, alpha=255):
    """Arc stroke; angles in degrees, 0 = east, positive clockwise (y down)."""
    steps = max(8, int(abs(a1 - a0) / 4))
    prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + r * math.cos(a), cy + r * math.sin(a))
        if prev:
            line(prev[0], prev[1], p[0], p[1], width, color, alpha)
        prev = p


def bezier(p0, p1, p2, p3, width, color, alpha=255):
    prev = p0
    for i in range(1, 25):
        t = i / 24
        mt = 1 - t
        x = (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
             + 3 * mt * t * t * p2[0] + t ** 3 * p3[0])
        y = (mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
             + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])
        line(prev[0], prev[1], x, y, width, color, alpha)
        prev = (x, y)


# ---------------------------------------------------------------- palette
NAVY_TOP = (13, 28, 56)
NAVY_HOR = (33, 68, 112)
SEA_TOP = (20, 88, 107)
SEA_BOT = (8, 42, 60)
GOLD = (255, 215, 106)
GOLD_DEEP = (240, 178, 62)
CREAM = (255, 243, 214)
RED = (228, 87, 77)
RED_DARK = (178, 58, 52)
PENGUIN = (28, 39, 51)
PENGUIN_LT = (44, 60, 78)
ORANGE = (245, 146, 58)
ROCK = (43, 58, 78)
ROCK_DARK = (30, 42, 60)
ROCK_WARM = (96, 84, 78)
WOOD = (122, 82, 54)
TEAL_LT = (64, 150, 164)
INK = (16, 24, 38)


def star(x, y, r, alpha=200):
    poly([(x, y - r), (x + r * 0.32, y - r * 0.32), (x + r, y),
          (x + r * 0.32, y + r * 0.32), (x, y + r),
          (x - r * 0.32, y + r * 0.32), (x - r, y),
          (x - r * 0.32, y - r * 0.32)], CREAM, alpha)


def boat(cx, cy, scale, hull, flip=False):
    """A little boat asleep: sail draped like a blanket, eye closed."""
    f = -1 if flip else 1
    s = scale
    # reflection: short warm glints under the hull
    ellipse(cx, cy + 36 * s, 44 * s, 6 * s, (255, 205, 110), 120)
    ellipse(cx - 8 * s, cy + 49 * s, 26 * s, 4 * s, (255, 205, 110), 80)
    # mast
    line(cx, cy - 6 * s, cx, cy - 92 * s, 7 * s, WOOD)
    # sail-blanket: soft triangle bellied by sleep, not wind
    poly([(cx + 4 * f * s, cy - 90 * s), (cx + 58 * f * s, cy - 14 * s),
          (cx + 30 * f * s, cy - 6 * s), (cx + 4 * f * s, cy - 10 * s)],
         CREAM)
    poly([(cx - 4 * f * s, cy - 84 * s), (cx - 40 * f * s, cy - 12 * s),
          (cx - 4 * f * s, cy - 10 * s)], (238, 220, 186))
    # pennant drooping
    poly([(cx, cy - 92 * s), (cx + 26 * f * s, cy - 84 * s),
          (cx, cy - 78 * s)], RED)
    # hull
    poly([(cx - 66 * s, cy - 12 * s), (cx + 66 * s, cy - 12 * s),
          (cx + 44 * s, cy + 26 * s), (cx - 44 * s, cy + 26 * s)], hull)
    poly([(cx - 66 * s, cy - 12 * s), (cx + 66 * s, cy - 12 * s),
          (cx + 62 * s, cy - 2 * s), (cx - 62 * s, cy - 2 * s)], CREAM)
    # closed eye on the hull: a peaceful downward curve
    arc(cx + 26 * f * s, cy + 2 * s, 13 * s, 15, 165, 5 * s, INK)
    # rosy cheek
    circle(cx + 46 * f * s, cy + 12 * s, 7 * s, (240, 150, 130), 170)
    # tiny stern lamp, dim and cosy
    circle(cx - 56 * f * s, cy - 22 * s, 10 * s, GOLD, 70)
    circle(cx - 56 * f * s, cy - 22 * s, 5 * s, GOLD)


def draw():
    # ---- sky & sea ------------------------------------------------------
    vgrad(0, 648, NAVY_TOP, NAVY_HOR)
    vgrad(648, 1024, SEA_TOP, SEA_BOT)

    # stars (deterministic scatter)
    seed = 1234567
    for _ in range(150):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        y = seed % 600
        r = 2 + (seed % 3)
        if 560 < x < 800 and y < 300:      # keep the lamp area clean
            continue
        star(x, y, r, 120 + seed % 110)
    star(120, 300, 9, 230)
    star(880, 120, 10, 230)
    star(470, 110, 8, 210)
    star(950, 300, 8, 200)

    # crescent moon, top-left, also sleepy
    circle(118, 118, 46, CREAM)
    circle(142, 104, 40, (18, 38, 72))
    arc(104, 128, 12, 20, 160, 5, (120, 110, 90))

    # soft halo behind the penguin so his dark silhouette reads on navy
    for i in range(10, 0, -1):
        r = 150 + i * 22
        ellipse(300, 520, r, r * 1.05, (150, 190, 225), 8)

    # distant headland silhouette on the horizon, right
    poly([(760, 648), (880, 606), (1024, 622), (1024, 648)], (16, 44, 74))

    # ---- light beam (behind boats, over sea) ----------------------------
    lamp = (678, 158)
    for spread, alpha in ((330, 26), (260, 34), (185, 44)):
        poly([lamp, (1024, 700 - spread * 0.55), (1024, 700 + spread * 0.75)],
             GOLD, alpha)
    # ---- rock the lighthouse stands on ----------------------------------
    # raised plateau: its back edge sits above the sea horizon behind the
    # bicycle, so the penguin rides on solid rock, not over open water
    poly([(0, 1024), (0, 662), (150, 628), (390, 642), (560, 692),
          (640, 724), (748, 738), (806, 820), (820, 1024)], ROCK)
    # lit plateau surface the bicycle stands on
    poly([(0, 662), (150, 628), (390, 642), (560, 692), (640, 760),
          (520, 856), (240, 900), (0, 884)], (58, 80, 104))
    poly([(0, 1024), (0, 950), (260, 900), (560, 872), (820, 920),
          (820, 1024)], ROCK_DARK)
    # warm lamplight kissing the rock near the tower
    poly([(520, 716), (640, 724), (748, 738), (700, 812), (560, 836)],
         ROCK_WARM, 110)
    # rock facets
    poly([(120, 760), (300, 744), (240, 830), (90, 850)], (74, 96, 120), 120)
    poly([(420, 760), (560, 800), (500, 880), (380, 856)], (74, 96, 120), 100)
    # foam where rock meets sea
    for x, y, w in ((812, 852, 46), (798, 916, 60), (760, 972, 52)):
        ellipse(x, y, w, 8, (190, 225, 230), 110)

    # ---- lighthouse ------------------------------------------------------
    # tower: tapered, red/cream bands
    tx, top_y, bot_y = 678, 212, 740
    def tower_half(y):
        t = (y - top_y) / (bot_y - top_y)
        return 58 + t * 34
    bands = [(212, 300, RED), (300, 392, CREAM), (392, 484, RED),
             (484, 576, CREAM), (576, 668, RED), (668, 740, CREAM)]
    for y0, y1, c in bands:
        poly([(tx - tower_half(y0), y0), (tx + tower_half(y0), y0),
              (tx + tower_half(y1), y1), (tx - tower_half(y1), y1)], c)
    # warm shading on the lamp side, cool shade on the far side
    poly([(tx + 18, top_y), (tx + tower_half(top_y), top_y),
          (tx + tower_half(bot_y), bot_y), (tx + 30, bot_y)], GOLD, 26)
    poly([(tx - tower_half(top_y), top_y), (tx - 30, top_y),
          (tx - 44, bot_y), (tx - tower_half(bot_y), bot_y)], INK, 30)
    # round window, glowing
    circle(tx, 440, 21, INK)
    circle(tx, 440, 15, GOLD)
    line(tx - 15, 440, tx + 15, 440, 5, INK)
    line(tx, 425, tx, 455, 5, INK)
    # arched door
    poly([(tx - 27, 740), (tx - 27, 668), (tx, 640), (tx + 27, 668),
          (tx + 27, 740)], (74, 48, 40))
    circle(tx + 14, 706, 5, GOLD)

    # gallery deck + railing
    poly([(tx - 84, 212), (tx + 84, 212), (tx + 72, 192), (tx - 72, 192)],
         (38, 52, 72))
    for i in range(-3, 4):
        line(tx + i * 22, 192, tx + i * 22, 168, 5, (38, 52, 72))
    line(tx - 72, 168, tx + 72, 168, 6, (38, 52, 72))

    # lamp room
    poly([(tx - 56, 192), (tx + 56, 192), (tx + 50, 104), (tx - 50, 104)],
         (52, 66, 88))
    poly([(tx - 44, 184), (tx + 44, 184), (tx + 39, 112), (tx - 39, 112)],
         GOLD)
    # lamp core + mullions
    circle(lamp[0], lamp[1], 30, (255, 248, 220))
    line(tx, 112, tx, 184, 7, (52, 66, 88))
    line(tx - 42, 148, tx + 42, 148, 6, (52, 66, 88))
    # roof + finial
    poly([(tx - 68, 106), (tx + 68, 106), (tx, 40)], RED_DARK)
    poly([(tx, 40), (tx + 68, 106), (tx + 20, 106)], RED)
    line(tx, 40, tx, 22, 7, (52, 66, 88))
    circle(tx, 18, 9, GOLD)

    # lamp glow (many faint steps, no banding)
    for i in range(9, 0, -1):
        circle(lamp[0], lamp[1], 34 + i * 19, GOLD, 12)
    circle(lamp[0], lamp[1], 26, (255, 250, 226))

    # ---- the golden belt: chainring -> lamp pulley -----------------------
    # Routed through the gap between penguin and lighthouse so the whole
    # run stays visible: pedals turn the gear, the belt turns the lamp.
    # Two separated strands with a dark gap read as a belt, not a beam.
    pulley = (tx - 66, 150)
    belt_col = GOLD_DEEP
    strand_a = ((338, 805), (628, 157))
    strand_b = ((306, 791), (596, 143))
    for (x1, y1), (x2, y2) in (strand_a, strand_b):
        line(x1, y1, x2, y2, 14, belt_col)
        line(x1, y1, x2, y2, 5, GOLD)
    # (plain strands: splice marks read as bamboo joints at thumbnail size)
    # pulley wheel on the side of the lamp room
    ring(pulley[0], pulley[1], 30, 13, GOLD_DEEP)
    circle(pulley[0], pulley[1], 10, (52, 66, 88))
    for ang in (20, 110, 200, 290):
        a = math.radians(ang)
        line(pulley[0], pulley[1],
             pulley[0] + 24 * math.cos(a), pulley[1] + 24 * math.sin(a),
             7, GOLD_DEEP)

    # ---- bicycle ---------------------------------------------------------
    rear, front = (178, 792), (452, 792)
    crank = (322, 798)
    seat = (262, 664)
    head_tube = (442, 656)
    # stationary trainer stand under the rear wheel
    poly([(96, 896), (262, 896), (238, 856), (120, 856)], WOOD)
    circle(140, 862, 17, (52, 66, 88))
    circle(218, 862, 17, (52, 66, 88))
    line(rear[0], rear[1], 120, 880, 12, (52, 66, 88))
    line(rear[0], rear[1], 238, 880, 12, (52, 66, 88))
    # wheels
    for hub in (rear, front):
        ring(hub[0], hub[1], 96, 17, INK)
        ring(hub[0], hub[1], 80, 6, (200, 214, 226))
        for k in range(8):
            a = math.radians(k * 45 + 12)
            line(hub[0], hub[1], hub[0] + 78 * math.cos(a),
                 hub[1] + 78 * math.sin(a), 4, (170, 190, 205), 200)
        circle(hub[0], hub[1], 13, GOLD_DEEP)
        circle(hub[0], hub[1], 6, INK)
    # spin arcs: the wheels are turning (fine steps = solid stroke)
    for hub, a0, a1 in ((rear, 150, 232), (front, -58, 24)):
        prev = None
        for i in range(83):
            a = math.radians(a0 + (a1 - a0) * i / 82)
            p = (hub[0] + 114 * math.cos(a), hub[1] + 114 * math.sin(a))
            if prev:
                line(prev[0], prev[1], p[0], p[1], 7, CREAM, 130)
            prev = p
    # frame
    frame = RED
    line(rear[0], rear[1], seat[0], seat[1], 15, frame)
    line(seat[0], seat[1], head_tube[0], head_tube[1], 15, frame)
    line(head_tube[0], head_tube[1], crank[0], crank[1], 15, frame)
    line(seat[0], seat[1], crank[0], crank[1], 15, frame)
    line(rear[0], rear[1], crank[0], crank[1], 13, frame)
    line(head_tube[0], head_tube[1], front[0], front[1], 13, frame)
    # chainring (the belt's drive gear) + chain to rear hub
    ring(crank[0], crank[1], 44, 15, GOLD_DEEP)
    ring(crank[0], crank[1], 44, 6, GOLD)
    for k in range(12):
        a = math.radians(k * 30)
        circle(crank[0] + 47 * math.cos(a), crank[1] + 47 * math.sin(a),
               6, GOLD_DEEP)
    line(crank[0] - 6, crank[1] - 32, rear[0] + 4, rear[1] - 14, 6,
         (90, 104, 122))
    line(crank[0] - 6, crank[1] + 32, rear[0] + 4, rear[1] + 14, 6,
         (90, 104, 122))
    # pedals: one up-forward, one down-back (mid-stroke)
    pedal_up = (368, 750)
    pedal_dn = (276, 846)
    line(crank[0], crank[1], pedal_up[0], pedal_up[1], 11, (52, 66, 88))
    line(crank[0], crank[1], pedal_dn[0], pedal_dn[1], 11, (52, 66, 88))
    line(pedal_up[0] - 24, pedal_up[1] + 8, pedal_up[0] + 24,
         pedal_up[1] + 8, 10, INK)
    line(pedal_dn[0] - 24, pedal_dn[1] + 8, pedal_dn[0] + 24,
         pedal_dn[1] + 8, 10, INK)
    # saddle + handlebar
    ellipse(seat[0] - 4, seat[1] - 8, 42, 15, (96, 62, 44))
    line(head_tube[0], head_tube[1], 428, 618, 12, (52, 66, 88))
    bezier((428, 618), (462, 600), (486, 616), (478, 646), 11, INK)
    circle(478, 646, 10, WOOD)

    # ---- penguin ----------------------------------------------------------
    # legs first (behind belly), feet planted on the pedals
    line(310, 664, pedal_up[0] - 8, pedal_up[1] - 14, 30, PENGUIN)
    line(256, 682, pedal_dn[0] - 6, pedal_dn[1] - 16, 30, PENGUIN)
    ellipse(pedal_up[0] + 8, pedal_up[1] - 6, 36, 14, ORANGE, rot=-0.12)
    ellipse(pedal_dn[0] + 8, pedal_dn[1] - 6, 36, 14, ORANGE, rot=0.08)
    # pedal bars under the feet, redrawn so the contact reads
    line(pedal_up[0] - 26, pedal_up[1] + 9, pedal_up[0] + 26,
         pedal_up[1] + 9, 10, INK)
    line(pedal_dn[0] - 26, pedal_dn[1] + 9, pedal_dn[0] + 26,
         pedal_dn[1] + 9, 10, INK)

    # tail
    poly([(168, 640), (104, 700), (176, 706)], PENGUIN)
    # body + head (one chubby silhouette, leaning into the pedalling)
    ellipse(272, 548, 138, 178, PENGUIN, rot=0.10)
    circle(292, 392, 108, PENGUIN)
    # warm rim light down his lamp side
    arc(292, 392, 104, -58, 42, 10, GOLD, 150)
    arc(272, 548, 150, -52, 30, 10, GOLD, 110)
    # belly
    ellipse(306, 592, 84, 118, CREAM, rot=0.08)
    # face patch
    ellipse(316, 404, 74, 82, CREAM, rot=0.06)

    # flipper reaching all the way to the handlebar grip
    bezier((352, 520), (424, 556), (462, 596), (486, 636), 38, PENGUIN)
    ellipse(488, 640, 20, 15, PENGUIN, rot=0.5)
    # handlebar redrawn over the flipper tip: hand wrapped on the grip
    line(head_tube[0], head_tube[1], 436, 612, 12, (52, 66, 88))
    bezier((436, 612), (470, 594), (496, 610), (490, 642), 11, INK)
    circle(490, 644, 11, WOOD)
    # far flipper tucked against the belly
    ellipse(238, 566, 30, 78, PENGUIN_LT, rot=0.35)

    # scarf: snug band + fluttering tail streaming behind
    poly([(204, 478), (140, 452), (84, 462), (116, 492), (78, 522),
          (148, 534), (210, 516)], RED)
    poly([(140, 452), (118, 494), (148, 534), (142, 482)], RED_DARK)
    arc(292, 468, 80, 18, 162, 32, RED)
    arc(292, 468, 88, 30, 150, 9, (240, 110, 96))
    circle(364, 502, 17, RED_DARK)

    # nightcap: a tall droopy cone well above the head, flopping left,
    # cream brim band across the forehead, pompom on the drooping tip
    poly([(262, 264), (176, 224), (118, 268), (140, 324), (218, 334),
          (260, 304)], (62, 96, 160))
    poly([(202, 354), (248, 260), (330, 226), (396, 300), (400, 348),
          (300, 334), (218, 366)], (62, 96, 160))
    poly([(248, 260), (202, 354), (218, 366), (268, 316), (292, 252)],
         (48, 76, 130))
    star(326, 290, 13, 230)
    star(196, 282, 11, 230)
    line(210, 356, 396, 340, 32, CREAM)
    circle(124, 302, 28, CREAM)
    circle(115, 292, 12, (255, 252, 240))

    # sleepy eyes: heavy lids sitting right on the eyes, one nearly shut
    ellipse(282, 398, 14, 15, INK)                    # near eye, half-mast
    poly([(264, 382), (302, 380), (302, 397), (264, 399)], CREAM)
    arc(282, 397, 17, 195, 345, 7, INK)               # drooping lid line
    ellipse(346, 394, 10, 12, INK)                    # far eye, a slit
    poly([(332, 380), (362, 379), (362, 393), (332, 394)], CREAM)
    arc(346, 393, 14, 200, 340, 6, INK)
    # eye shine, barely awake
    circle(286, 404, 4, (255, 255, 255))
    # rosy cheek
    circle(256, 434, 15, (240, 150, 130), 140)

    # the big yawn: orange beak pointing right, opened wide around
    # a dark mouth with a little tongue
    poly([(332, 412), (418, 432), (342, 444)], ORANGE)
    poly([(338, 452), (410, 446), (348, 478)], ORANGE)
    ellipse(366, 442, 27, 21, (96, 40, 44), rot=0.08)
    ellipse(370, 454, 17, 9, (232, 120, 128), rot=0.08)

    # sleep bubbles drifting up from the yawn (no letters, just bubbles)
    for x, y, r in ((436, 402, 10), (462, 362, 15), (496, 312, 21)):
        ring(x, y, r, 5, (200, 224, 242), 190)
        circle(x - r * 0.35, y - r * 0.35, r * 0.22, (230, 244, 252), 200)

    # ---- sleeping boats in the beam --------------------------------------
    boat(852, 742, 1.0, (64, 110, 150))
    boat(944, 848, 0.82, RED_DARK, flip=True)
    boat(776, 884, 0.72, (46, 128, 116))

    # warm wash over the boats so they sit inside the light
    poly([lamp, (1024, 512), (1024, 1024), (760, 1024)], GOLD, 20)

    # ---- sea sparkle & waves (kept clear of the boats) -------------------
    for x, y, w in ((968, 700, 30), (716, 712, 22), (742, 792, 18),
                    (856, 812, 20), (884, 946, 36), (966, 972, 28),
                    (700, 980, 30)):
        line(x - w, y, x + w, y, 5, TEAL_LT, 80)
    # golden glints where the beam touches the water, in the gaps
    for x, y, w in ((770, 726, 20), (982, 756, 22), (848, 838, 18),
                    (912, 908, 26), (796, 952, 24)):
        line(x - w, y, x + w, y, 7, GOLD, 110)

    # vignette corners for storybook depth
    for r, a in ((780, 8), (880, 10), (1000, 13)):
        ring(512, 470, r, 130, (4, 10, 24), a)


def downscale():
    """Box-downscale the 2x buffer to 1024x1024 RGB bytes."""
    out = bytearray(1024 * 1024 * 3)
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            j = o + 3 * x
            out[j] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2
            out[j + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1]
                          + buf[i1 + 4]) >> 2
            out[j + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2]
                          + buf[i1 + 5]) >> 2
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

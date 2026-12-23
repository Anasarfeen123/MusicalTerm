"""The dancer: a stick figure with joints, drawn smoothly in pixels, and the party around it."""

import math
import random

from PIL import Image, ImageDraw

from .screen import mix
from .themes import rainbow

DARK = (16, 16, 19)
FINE = 3  # everything is drawn this many times larger, then shrunk, so edges are smooth

# A pose is a lean and eight limb angles in degrees, then height off the floor. An arm or leg at 0 hangs straight down, 90 points
# outwards, 180 points up, and below 0 it crosses the body: left upper arm, left forearm, right upper arm, right forearm,
# left thigh, left shin, right thigh, right shin.
REST = (0, 14, 6, 14, 6, 9, 3, 9, 3, 0)


def mirror(pose):
    lean, a, b, c, d, e, f, g, h, up = pose
    return (-lean, c, d, a, b, g, h, e, f, up)


def both(pose):
    return [pose, mirror(pose)]


MOVES = [
    both((11, 48, 128, 34, -32, 6, 0, 30, 6, 0)),                                                  # step and swing
    both((-11, 150, 196, 158, 128, 10, 0, 22, 8, 0)),                                              # wave overhead
    [(-9, 142, 142, 52, -66, 30, 8, 8, 0, 0), (9, -34, -34, 52, -66, 8, 0, 28, 8, 0)],             # disco point
    both((5, 28, 152, 34, -6, 66, -26, 5, 0, 0.03)),                                               # knees up
    [(0, 24, 74, 24, 74, 40, -24, 40, -24, 0), (0, 138, 146, 138, 146, 34, 30, 34, 30, 0.17)],     # star jump
    both((0, 90, 178, 90, 4, 26, -8, 26, -8, 0)),                                                  # one arm up, one down
    [(0, 158, 206, 158, 206, 9, 2, 9, 2, 0.02), (0, 92, 84, 92, 84, 24, 4, 24, 4, 0)],             # clap overhead
    both((16, 74, 74, 112, 112, 2, 0, 40, 16, 0)),                                                 # lean and glide
]


def pose(step, since, k=0, still=False):
    """The pose on beat number `step`, `since` frames after it. `k` picks another dancer's part."""
    if still:
        return REST

    def at(n):
        n = max(0, n)
        move = MOVES[(n // 8 + k * 3) % len(MOVES)]
        return move[(n + k) % len(move)]
    t = min(1.0, since / 5)
    t = 1 - (1 - t) ** 3
    return tuple(a + (b - a) * t for a, b in zip(at(step - 1), at(step)))


def joints(pose, size):
    """Where every joint is, for a figure `size` tall standing at 0, 0. Up is negative."""
    lean, la, lf, ra, rf, lt, ls, rt, rs, up = pose

    def go(start, angle, length, side=1):
        a = math.radians(angle)
        return (start[0] + math.sin(a) * length * side * size, start[1] + math.cos(a) * length * size)
    hip = (0.0, 0.0)
    neck = go(hip, 180 - lean, 0.33)
    head = go(neck, 180 - lean * 1.4, 0.135)
    out = {"hip": hip, "neck": neck, "head": head}
    for name, side, a, f, t, s in (("l", -1, la, lf, lt, ls), ("r", 1, ra, rf, rt, rs)):
        out[name + "elbow"] = go(neck, a, 0.165, side)
        out[name + "hand"] = go(out[name + "elbow"], f, 0.165, side)
        out[name + "knee"] = go(hip, t, 0.2, side)
        out[name + "foot"] = go(out[name + "knee"], s, 0.2, side)
    low = max(out["lfoot"][1], out["rfoot"][1])  # whatever the pose, the lower foot is on the floor
    return {name: (x, y - low - up * size) for name, (x, y) in out.items()}


def figure(draw, x, floor, size, pose, head, body, legs):
    j = {name: ((x + a) * FINE, (floor + b) * FINE) for name, (a, b) in joints(pose, size).items()}
    thick = max(1.5, size * 0.062) * FINE

    def limb(color, *names):
        points = [j[n] for n in names]
        draw.line(points, fill=color, width=round(thick), joint="curve")
        for px, py in points:
            draw.ellipse((px - thick / 2, py - thick / 2, px + thick / 2, py + thick / 2), fill=color)
    limb(legs, "hip", "lknee", "lfoot")
    limb(legs, "hip", "rknee", "rfoot")
    limb(body, "neck", "hip")
    limb(body, "neck", "lelbow", "lhand")
    limb(body, "neck", "relbow", "rhand")
    r, (hx, hy) = size * 0.095 * FINE, j["head"]
    draw.ellipse((hx - r, hy - r, hx + r, hy + r), fill=head)


def _pixels(image, w, h):
    data = image.resize((w, h), Image.Resampling.BOX).tobytes()
    out = []
    for i in range(0, len(data), 4):
        a = data[i + 3]
        # Few shades, so most of the picture stays the same from one frame to the next.
        out.append(None if a < 14 else tuple(v & 0xF8 for v in mix(DARK, data[i:i + 3], round(a / 255 * 16) / 16)))
    return out


def solo(w, h, step, since, beat, still, glow, white):
    """One dancer in a spotlight. `w` and `h` are in pixels; the floor is the last row but one."""
    image = Image.new("RGBA", (w * FINE, h * FINE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    floor, size = h - 3, min(h * 0.74, w * 0.62)
    reach = size * 0.62 * (1 + beat * 0.12)
    for ring in range(4):  # a pool of light, brighter towards the middle
        r = reach * (1 - ring * 0.2)
        draw.ellipse(((w / 2 - r) * FINE, (floor - 0.6 - (3 - ring) * 0.3) * FINE, (w / 2 + r) * FINE, (floor + 2.2 - ring * 0.2) * FINE),
                     fill=(*glow, int(50 + ring * 42 + beat * 60)))
    figure(draw, w / 2, floor, size, pose(step, since, 0, still), glow, white, mix(white, glow, 0.45))
    return _pixels(image, w, h)


def alone(w, h, step, since, glow, white):
    """A small dancer whose feet touch the last row."""
    image = Image.new("RGBA", (w * FINE, h * FINE), (0, 0, 0, 0))
    figure(ImageDraw.Draw(image), w / 2, h - 0.9, h * 0.86, pose(step, since), glow, white, mix(white, glow, 0.45))
    return _pixels(image, w, h)


def party(w, h, ticks, step, since, beat, still, levels):
    """Three dancers on a lit floor, under a mirror ball."""
    image = Image.new("RGBA", (w * FINE, h * FINE), (0, 0, 0, 0))
    depth = max(5, h // 7)
    floor, cx, ball = h - depth, w / 2, max(2.5, h * 0.065)
    top = ball + 2.5

    # Beams sweep from the mirror ball. They change colour on the beat.
    for i in range(5):
        beam = Image.new("RGBA", image.size, (0, 0, 0, 0))
        aim = cx + math.sin(ticks // 2 * 0.09 + i * 1.257) * w * 0.62
        spread = w * 0.085
        ImageDraw.Draw(beam).polygon([(cx * FINE, top * FINE), ((aim - spread) * FINE, floor * FINE), ((aim + spread) * FINE, floor * FINE)],
                                     fill=(*rainbow(i / 5 + step * 0.13), 38 + int(beat * 3) * 12))
        image.alpha_composite(beam)
    draw = ImageDraw.Draw(image)

    # The floor: tiles in perspective, each column as bright as its part of the music.
    columns, rows = 10, 3
    for r in range(rows):
        y0, y1 = floor + depth * (r / rows) ** 1.3, floor + depth * ((r + 1) / rows) ** 1.3
        for i in range(columns):
            level = levels[round(i / (columns - 1) * (len(levels) - 1))]
            lit = (i + r + step) % 2
            color = mix(DARK, rainbow(i / columns + r * 0.09 + step * 0.07), 0.16 + (0.3 + 0.54 * round(level * 5) / 5) * lit)

            def edge(at, y):
                return cx + (at / columns - 0.5) * w * (0.84 + 0.3 * (y - floor) / depth)
            draw.polygon([(edge(a, y) * FINE, y * FINE) for a, y in ((i, y0), (i + 1, y0), (i + 1, y1), (i, y1))], fill=(*color, 255))

    # The mirror ball.
    draw.line((cx * FINE, 0, cx * FINE, 3 * FINE), fill=(150, 150, 160, 255), width=FINE)
    draw.ellipse(((cx - ball) * FINE, 2 * FINE, (cx + ball) * FINE, (2 + ball * 2) * FINE), fill=(120, 122, 140, 255))
    turn = ticks // 3
    for a in range(-int(ball), int(ball) + 1):
        for b in range(int(ball * 2)):
            if (a + 0.5) ** 2 + (b + 0.5 - ball) ** 2 < (ball - 0.4) ** 2 and (a * 7 + b * 13 + turn) % 5 < 2:
                shine = (255, 255, 255) if (a * 3 + b * 5 + turn) % 7 == 0 else rainbow((a + b + turn) / 9)
                draw.rectangle(((cx + a) * FINE, (2 + b) * FINE, (cx + a + 1) * FINE - 1, (3 + b) * FINE - 1), fill=(*shine, 255))

    # Confetti, falling and swaying.
    dice = random.Random(7)
    for i in range(w * h // 95):
        x, y, speed, sway = dice.random() * w, dice.random() * floor, 0.22 + dice.random() * 0.3, dice.random() * 6
        px, py = int(x + math.sin(ticks * 0.09 + sway) * 2) * FINE, int((y + ticks * speed) % floor) * FINE
        draw.rectangle((px, py, px + FINE - 1, py + FINE - 1), fill=(*rainbow(i * 0.29), 235))

    size = min((floor - top) * 0.8, w * 0.4)
    crew = [(-1, 0.84), (1, 0.84), (0, 1.0)] if w >= 34 else [(0, 1.0)]
    for side, scale in crew:  # the one in the middle is drawn last, in front
        color = rainbow(0.12 + side * 0.33 + step * 0.05)
        figure(draw, cx + side * w * 0.3, floor + (2.2 if not side else 1), size * scale, pose(step, since, side % 3, still),
               mix(color, (255, 255, 255), 0.25), mix(color, (255, 255, 255), 0.6), color)
    return _pixels(image, w, h)

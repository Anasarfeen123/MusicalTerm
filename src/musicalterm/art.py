"""Album pictures as coloured half blocks, and the record that spins when there is no picture."""

import colorsys
import io
import math

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps, ImageStat

from .screen import mix


def open_cover(data):
    """The picture as a square, with nothing important cut off."""
    image = Image.open(io.BytesIO(data))
    image.draft("RGB", (1280, 1280))
    return square(image.convert("RGB"))


def square(image, side=640):
    w, h = image.size
    small = min(w, h)
    x, y = (w - small) // 2, (h - small) // 2
    middle = image.crop((x, y, x + small, y + small))
    if max(w, h) > small * 1.1 and not _empty_edges(image):
        # A wide picture: keep all of it, over a soft, dark copy of itself.
        back = middle.resize((side, side)).filter(ImageFilter.GaussianBlur(side / 16))
        back = ImageEnhance.Brightness(back).enhance(0.45)
        whole = ImageOps.contain(image, (side, side), Image.Resampling.LANCZOS)
        back.paste(whole, ((side - whole.width) // 2, (side - whole.height) // 2))
        return back
    return middle.resize((side, side), Image.Resampling.LANCZOS)


def _empty_edges(image):
    """YouTube pads square album covers into a wide frame. The padding is plain or blurred, so it has no fine detail."""
    grey = image.convert("L").resize((320, 180))
    detail = ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(2)))
    return all(ImageStat.Stat(detail.crop(box)).mean[0] < 1.0 for box in ((4, 4, 66, 176), (254, 4, 316, 176)))


def tint(image):
    """The cover's most characteristic colour, bright enough to read as text, or None if it has no real colour."""
    small = image.resize((48, 48)).quantize(12)
    palette, best = small.getpalette(), (0, None)
    for count, i in small.getcolors():
        r, g, b = (c / 255 for c in palette[i * 3:i * 3 + 3])
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        if s < 0.18 or l < 0.12:
            continue  # greys and near-blacks say nothing about the cover
        score = count ** 0.6 * (0.08 + s) * (1 - abs(l - 0.55))
        if score > best[0]:
            best = (score, tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, min(0.78, max(0.62, l)), s)))
    return best[1]


def haze(image, w, h):
    """The cover as a soft, dark glow, for words to be read over."""
    soft = image.resize((64, 64)).filter(ImageFilter.GaussianBlur(9)).resize((w, h), Image.Resampling.BICUBIC).tobytes()
    out = []
    for i in range(0, len(soft), 3):
        light = max(soft[i:i + 3])
        out.append(tuple(round(v * min(0.42, 62 / max(1, light))) for v in soft[i:i + 3]))
    return out


def pixels(image, w, h):
    data = image.resize((w, h), Image.Resampling.LANCZOS).tobytes()
    return [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]


def record(side, turn, label, groove=(30, 30, 34)):
    """A spinning record, `side` pixels square."""
    out, c = [], (side - 1) / 2
    for y in range(side):
        for x in range(side):
            dx, dy = (x - c) / (side / 2), (y - c) / (side / 2)
            r = math.hypot(dx, dy)
            if r > 0.99:
                out.append(None)
            elif r < 0.05:
                out.append((12, 12, 14))
            elif r < 0.33:
                angle = (math.atan2(dy, dx) / math.tau + turn) % 1
                out.append(mix(label, (20, 20, 24), 0.55 if angle < 0.12 and r > 0.16 else 0.0))
            else:
                shine = max(0, math.cos(2 * (math.atan2(dy, dx) - 0.8))) ** 6
                ring = 0.5 + 0.5 * math.sin(r * side * 1.7)
                out.append(mix(mix(groove, (14, 14, 17), ring), (150, 150, 160), shine * 0.35))
    return out


def draw(canvas, x, y, w, px):
    """Two pixels per cell: the top half in the text colour, the bottom half in the background colour."""
    for row in range(0, len(px) // w - 1, 2):
        for col in range(w):
            top, low = px[row * w + col], px[(row + 1) * w + col]
            if top is None and low is None:
                continue
            if top is None:
                canvas.put(x + col, y + row // 2, "▄", low)
            else:
                canvas.put(x + col, y + row // 2, "▀", top, low)

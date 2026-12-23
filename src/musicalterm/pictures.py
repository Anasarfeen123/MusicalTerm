"""Real pictures in terminals that can show them, by whichever of the three common methods the terminal speaks."""

import base64
import io
import os
import re

SAMPLES = ("क्य", "कि", "👍🏽", "❤️")  # two joined consonants, a vowel sign, a coloured hand, a red heart
# kitty graphics?  size of a cell?  does a letter of double size move the cursor by two?  how wide are the samples?  what are you?
QUERY = ("\x1b_Gi=31,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\\x1b[16t\x1b[8m\r\x1b[6n\x1b]66;s=2; \x07\x1b[6n"
         + "".join(f"\r{sample}\x1b[6n" for sample in SAMPLES) + "\x1b[0m\x1b[c")
_DONE = re.compile(rb"\x1b\[\?([\d;]*)c")


def understood(reply):
    """Whether the terminal has answered the last question."""
    return bool(_DONE.search(reply))


def method(reply, env=os.environ):
    """("kitty", "iterm", "sixel" or None, (cell width, cell height) in pixels) from the terminal's answers."""
    size = re.search(rb"\x1b\[6;(\d+);(\d+)t", reply)
    cell = (int(size[2]), int(size[1])) if size and int(size[1]) and int(size[2]) else (10, 20)
    kind, done = None, _DONE.search(reply)
    if b"\x1b_Gi=31;OK" in reply:
        kind = "kitty"
    elif env.get("TERM_PROGRAM") in ("iTerm.app", "WezTerm"):
        kind = "iterm"
    elif done and b"4" in done[1].split(b";")[1:]:
        kind = "sixel"
    return kind, cell


def _columns(reply):
    return [int(c) for c in re.findall(rb"\x1b\[\d+;(\d+)R", reply)]


def big_letters(reply):
    """Whether the terminal can draw letters at twice the size. Kitty can, since version 0.40."""
    columns = _columns(reply)
    return len(columns) >= 2 and columns[1] - columns[0] == 2


def widths(reply):
    """The cells each of the samples took, or nothing if the terminal didn't say."""
    return [c - 1 for c in _columns(reply)[2:]]


def leftover(reply):
    """What the listener typed while the terminal was answering."""
    return re.sub(rb"\x1b_G.*?\x1b\\|\x1b\[6;\d+;\d+t|\x1b\[\d+;\d+R|\x1b\[\?[\d;]*c", b"", reply, flags=re.S)


def _png(image):
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=1)
    return base64.standard_b64encode(out.getvalue()).decode()


def sixel(image):
    image = image.convert("RGB").quantize(128)
    w, h = image.size
    palette, data = image.getpalette(), image.tobytes()
    out = [f'\x1bP0;1q"1;1;{w};{h}']
    for i in range(len(palette) // 3):
        r, g, b = (round(v * 100 / 255) for v in palette[i * 3:i * 3 + 3])
        out.append(f"#{i};2;{r};{g};{b}")
    for top in range(0, h, 6):
        rows = [data[y * w:(y + 1) * w] for y in range(top, min(h, top + 6))]
        for color in sorted(set(b"".join(rows))):
            bits = [0] * w
            for r, row in enumerate(rows):
                x = row.find(color)
                while x >= 0:
                    bits[x] |= 1 << r
                    x = row.find(color, x + 1)
            text = "".join(chr(63 + b) for b in bits).rstrip("?")
            text = re.sub(r"(.)\1{3,}", lambda m: f"!{len(m[0])}{m[1]}", text)
            out.append(f"#{color}{text}$")
        out.append("-")
    out.append("\x1b\\")
    return "".join(out)


def show(kind, image, x, y, cols, rows, cell):
    """The text that puts a picture over cols × rows cells, with its corner at cell x, y."""
    at = f"\x1b[{y + 1};{x + 1}H"
    w, h = cols * cell[0], rows * cell[1]
    if kind == "kitty":
        data = _png(image)
        parts = [data[i:i + 4096] for i in range(0, len(data), 4096)]
        out = [at]
        for i, part in enumerate(parts):
            head = f"a=T,f=100,i=77,p=1,q=2,C=1,c={cols},r={rows}," if i == 0 else "q=2,"
            out.append(f"\x1b_G{head}m={int(i + 1 < len(parts))};{part}\x1b\\")
        return "".join(out)
    if kind == "iterm":
        return f"{at}\x1b]1337;File=inline=1;width={cols};height={rows};preserveAspectRatio=0;doNotMoveCursor=1:{_png(image)}\x07"
    from PIL import Image
    return at + sixel(image.resize((w, h // 6 * 6), Image.Resampling.LANCZOS))


def hide(kind):
    """Kitty pictures lie on their own layer and must be removed; the others vanish when the cells are drawn over."""
    return "\x1b_Ga=d,d=I,i=77,q=2\x1b\\" if kind == "kitty" else ""


def block(w, h, cell):
    """The cells that make the largest square within w × h cells."""
    side = min(w * cell[0], h * cell[1])
    return max(1, min(w, round(side / cell[0]))), max(1, min(h, round(side / cell[1])))

"""Drawing in the terminal: a grid of coloured cells, sent as the smallest change from the last frame."""

import contextlib
import os
import re
import select
import signal
import sys
import time
import unicodedata

from . import pictures

BLANK = (" ", None, None, 0)
BOLD, ITALIC, BIG = 1, 2, 4  # BIG: twice as wide and high, over a block of cells


def char_width(ch):
    if ch < "\u0300":
        return 1
    if unicodedata.combining(ch) or unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1


def text_width(text):
    return sum(map(char_width, text))


def clean(text):
    """One line without control characters, so a song title can't send commands to the terminal."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())


def fit(text, width):
    """Shorten text to a number of columns, ending in … if something was cut."""
    if text_width(text) <= width:
        return text
    if width <= 0:
        return ""
    out, used = [], 0
    for ch in text:
        used += char_width(ch)
        if used > width - 1:
            break
        out.append(ch)
    return "".join(out).rstrip() + "…"


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def rgb256(i):
    """The colour of an entry in the terminal's 256-colour table."""
    if i < 16:
        return [(0, 0, 0), (205, 0, 0), (0, 205, 0), (205, 205, 0), (0, 0, 238), (205, 0, 205), (0, 205, 205), (229, 229, 229),
                (127, 127, 127), (255, 0, 0), (0, 255, 0), (255, 255, 0), (92, 92, 255), (255, 0, 255), (0, 255, 255), (255, 255, 255)][i]
    if i >= 232:
        return (8 + (i - 232) * 10,) * 3
    i -= 16
    return tuple(0 if v == 0 else 55 + v * 40 for v in (i // 36, i // 6 % 6, i % 6))


def to256(rgb):
    r, g, b = rgb
    cube = [0 if v < 48 else 1 if v < 115 else (v - 35) // 40 for v in rgb]
    c = tuple(0 if v == 0 else 55 + v * 40 for v in cube)
    grey = max(0, min(23, (round((r + g + b) / 3) - 3) // 10))
    k = (8 + grey * 10,) * 3
    if sum((x - y) ** 2 for x, y in zip(rgb, k)) < sum((x - y) ** 2 for x, y in zip(rgb, c)):
        return 232 + grey
    return 16 + cube[0] * 36 + cube[1] * 6 + cube[2]


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.cells = [BLANK] * (w * h)
        self.picture = None  # (image, x, y, columns, rows), drawn over blank cells

    def put(self, x, y, text, fg=None, bg=None, style=0, right=None):
        """Write text at a cell. Nothing is drawn at or past the column `right`."""
        right = self.w if right is None else min(right, self.w)
        if not 0 <= y < self.h:
            return x
        row = y * self.w
        for ch in text:
            n = char_width(ch)
            if n == 0:  # an accent or vowel sign belongs to the letter before it
                k = row + x - 1
                if 0 < x <= self.w and unicodedata.category(ch) in ("Mn", "Me"):
                    k -= self.cells[k][0] == "" and x > 1
                    self.cells[k] = (self.cells[k][0] + ch, *self.cells[k][1:])
                continue
            if x + n > right:
                break
            if x >= 0:
                self.cells[row + x] = (ch, fg, bg, style)
                if n == 2:
                    self.cells[row + x + 1] = ("", fg, bg, style)
            x += n
        return x

    def put_big(self, x, y, ch, fg=None, bg=None, style=0):
        """Write one letter at twice the size. The first cell holds it, and the rest of its block is marked as taken."""
        w = char_width(ch) * 2
        if w and 0 <= x <= self.w - w and 0 <= y < self.h - 1:
            for r in (0, 1):
                for c in range(w):
                    self.cells[(y + r) * self.w + x + c] = ("" if r or c else ch, fg, bg, style | BIG)

    def center(self, x, y, w, text, fg=None, style=0, bg=None):
        text = fit(text, w)
        self.put(x + (w - text_width(text)) // 2, y, text, fg, bg, style, right=x + w)

    def box(self, x, y, w, h, color, label="", label_color=None, right_label=""):
        self.put(x, y, "╭" + "━" * (w - 2) + "╮", color)
        for r in range(y + 1, y + h - 1):
            self.put(x, r, "┃", color)
            self.put(x + w - 1, r, "┃", color)
        self.put(x, y + h - 1, "╰" + "━" * (w - 2) + "╯", color)
        if label:
            self.center(x + 1, y, w - 2, f"  {label}  ", label_color or color, BOLD)

    def rule(self, x, y, w, color):
        self.put(x, y, "┣" + "━" * (w - 2) + "┫", color)

    def clear(self, x, y, w, h):
        for r in range(max(0, y), min(self.h, y + h)):
            for c in range(max(0, x), min(self.w, x + w)):
                self.cells[r * self.w + c] = BLANK

    def text(self):
        return "\n".join("".join(c[0] for c in self.cells[r * self.w:(r + 1) * self.w]).rstrip() for r in range(self.h))


def _sgr(cell, truecolor):
    _, fg, bg, style = cell
    codes = ["0"]
    if style & BOLD:
        codes.append("1")
    if style & ITALIC:
        codes.append("3")
    for base, color in ((38, fg), (48, bg)):
        if color is not None:
            codes.append(f"{base};2;{color[0]};{color[1]};{color[2]}" if truecolor else f"{base};5;{to256(color)}")
    return "\x1b[" + ";".join(codes) + "m"


def encode(old, new, truecolor=True):
    """The text to send so a terminal showing `old` (or anything, if None) shows `new`."""
    full = old is None or (old.w, old.h) != (new.w, new.h)
    out, look = ["\x1b[0m\x1b[2J"] if full else [], None
    if not full:
        # Large letters that go away are erased first. If they are only written over, Kitty goes on treating
        # their lower cells as part of a letter, and pushes whatever is drawn there to the right.
        for i, cell in enumerate(old.cells):
            if cell[3] & BIG and cell[0] and not (new.cells[i][3] & BIG and text_width(new.cells[i][0]) == text_width(cell[0])):
                for row in (1, 2):
                    out.append(f"\x1b[0m\x1b[{i // old.w + row};{i % old.w + 1}H\x1b[{text_width(cell[0]) * 2}X")
    for y in range(new.h):
        row, at = y * new.w, None
        for x in range(new.w):
            cell = new.cells[row + x]
            if cell[0] == "" or (cell == (BLANK if full else old.cells[row + x])):
                continue
            if at != x:
                out.append(f"\x1b[{y + 1};{x + 1}H")
            if cell[1:] != look:
                out.append(_sgr(cell, truecolor))
                look = cell[1:]
            if cell[3] & BIG:
                out.append(f"\x1b]66;s=2;{cell[0]}\x07")
                at = None  # say where to go next, whatever the terminal did with the cursor
            else:
                out.append(cell[0])
                at = x + text_width(cell[0])
    if out and look is not None:
        out.append("\x1b[0m")
    return "".join(out)


_KEYS = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end", "Z": "backtab",
         "1~": "home", "4~": "end", "5~": "pageup", "6~": "pagedown", "3~": "delete"}
_CSI = re.compile(rb"\x1b(?:\[|O)([0-9;<?]*)([@-~])")
_PASTE = re.compile(rb"\x1b\[200~(.*?)\x1b\[201~", re.S)


def parse_keys(data, final=True):
    """Turn terminal input into key names, characters, ("paste", text) and ("mouse", kind, x, y).

    Returns the events and the bytes that still need more input (none if `final`)."""
    events = []
    while data:
        if data[:1] == b"\x1b":
            if data.startswith(b"\x1b[200~"):
                m = _PASTE.match(data)
                if not m:
                    if not final:
                        return events, data
                    data = data[6:]
                    continue
                events.append(("paste", clean(m[1].decode("utf-8", "replace"))))
                data = data[m.end():]
                continue
            m = _CSI.match(data)
            if m:
                args, end = m[1].decode(), m[2].decode()
                if args.startswith("<"):
                    try:
                        b, x, y = map(int, args[1:].split(";"))
                    except ValueError:
                        b = -1
                    kind = {64: "wheelup", 65: "wheeldown"}.get(b) or ("click" if b == 0 and end == "M" else "drag" if b == 32 else "move" if b == 35 else None)
                    if kind:
                        events.append(("mouse", kind, x - 1, y - 1))
                else:
                    name = _KEYS.get(end) or _KEYS.get(args.split(";")[0] + end)
                    if name in ("up", "down") and args.endswith(";2"):
                        name = "shift-" + name
                    if name:
                        events.append(name)
                data = data[m.end():]
                continue
            if data[1:2] == b"_":  # a late answer about pictures
                end = data.find(b"\x1b\\", 2)
                if end < 0 and not final:
                    return events, data
                data = data[end + 2:] if end >= 0 else b""
                continue
            if not final and (len(data) == 1 or data[1:2] in b"[O"):
                return events, data
            events.append("esc")
            data = data[1:]
            continue
        size = 1 if data[0] < 0xC0 else 2 if data[0] < 0xE0 else 3 if data[0] < 0xF0 else 4
        if len(data) < size and not final:
            return events, data
        ch = data[:size].decode("utf-8", "ignore")
        data = data[size:]
        special = {"\r": "enter", "\n": "enter", "\t": "tab", "\x7f": "backspace", "\x08": "backspace",
                   "\x03": "ctrl-c", "\x15": "ctrl-u", "\x17": "ctrl-w"}.get(ch)
        if special:
            events.append(special)
        elif ch and ch.isprintable():
            events.append(ch)
    return events, b""


class Terminal:
    """The real terminal, in full-screen mode for as long as the `with` block lasts."""

    def __init__(self):
        self.fd, self.out = sys.stdin.fileno(), sys.stdout
        term = os.environ.get("TERM", "")
        self.truecolor = os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit") or any(
            t in term for t in ("kitty", "alacritty", "ghostty", "foot", "direct", "wezterm"))
        self.shown, self.pending = None, b""
        self.pictures, self.cell, self.big = None, (10, 20), False
        self.shape = ""

    def __enter__(self):
        import termios
        import tty
        self.saved = termios.tcgetattr(self.fd)
        tty.setraw(self.fd)
        self.out.write("\x1b[?1049h\x1b[?25l\x1b[?2004h\x1b[?1000h\x1b[?1002h\x1b[?1003h\x1b[?1006h\x1b]2;MusicalTerm\x07")
        self.out.flush()
        self.ask()
        self.old_winch = signal.signal(signal.SIGWINCH, lambda *_: setattr(self, "shown", None))
        return self

    def ask(self):
        """Find out whether this terminal can show pictures and large letters."""
        self.out.write(pictures.QUERY)
        self.out.flush()
        reply, end = b"", time.monotonic() + 0.6
        while not pictures.understood(reply) and (left := end - time.monotonic()) > 0:
            if select.select([self.fd], [], [], left)[0]:
                reply += os.read(self.fd, 4096)
        self.pictures, self.cell = pictures.method(reply)
        self.big = pictures.big_letters(reply)
        self.pending = pictures.leftover(reply)

    def __exit__(self, *_):
        import termios
        with contextlib.suppress(OSError, termios.error):  # the window may already be gone
            self.restore(termios)

    def restore(self, termios):
        signal.signal(signal.SIGWINCH, self.old_winch)
        self.out.write(pictures.hide(self.pictures) + "\x1b]22;\x1b\\\x1b[?1006l\x1b[?1003l\x1b[?1002l\x1b[?1000l\x1b[?2004l\x1b[0m\x1b[?25h\x1b[?1049l")
        self.out.flush()
        termios.tcsetattr(self.fd, termios.TCSAFLUSH, self.saved)

    def size(self):
        return os.get_terminal_size(self.out.fileno())

    def show(self, canvas):
        old, new = self.shown.picture if self.shown else None, canvas.picture
        same = self.shown is not None and (old is new or bool(old and new) and old[0] is new[0] and old[1:] == new[1:])
        before = after = ""
        if not same:
            before = pictures.hide(self.pictures)
            if self.pictures != "kitty":
                self.shown = None  # drawing every cell again is what removes the old picture
            if new:
                after = pictures.show(self.pictures, *new, self.cell)
        data = before + encode(self.shown, canvas, self.truecolor) + after
        self.shown = canvas
        if data:
            self.out.write("\x1b[?2026h" + data + "\x1b[?2026l")
            self.out.flush()

    def pointer(self, shape):
        """Change the mouse pointer. Kitty, Ghostty, foot and some others do it; the rest ignore the request."""
        if shape != self.shape:
            self.shape = shape
            self.out.write(f"\x1b]22;{shape}\x1b\\")
            self.out.flush()

    def keys(self, wait):
        """Input that arrives within `wait` seconds."""
        try:
            ready = select.select([self.fd], [], [], wait)[0]
        except InterruptedError:
            return []
        if ready:
            data = os.read(self.fd, 65536)
            if not data:
                return ["ctrl-c"]
            events, self.pending = parse_keys(self.pending + data, final=False)
            return events
        events, self.pending = parse_keys(self.pending, final=True)
        return events

"""How the player looks."""

import math
import time

from . import art, letters, lyrics, pictures, stage
from .screen import BOLD, ITALIC, Canvas, fit, mix, text_width
from .screen import letters as split
from .themes import Palette, rainbow

# The name in pixels. Two rows of pixels make one row of text.
BANNER = """
##.....##...............##...............##.########........................
###...###...............##...............##.########........................
####.####.##..##..#####.....#####.#####..##....##.....####..##.##.#########.
#########.##..##.######.##.######.######.##....##....######.#####.##########
##.###.##.##..##.##.....##.##.........##.##....##....##..##.###...##..##..##
##..#..##.##..##.#####..##.##......#####.##....##....######.##....##..##..##
##.....##.##..##..#####.##.##.....######.##....##....######.##....##..##..##
##.....##.##..##.....##.##.##.....##..##.##....##....##.....##....##..##..##
##.....##.######.######.##.######.######.##....##....######.##....##..##..##
##.....##..#####.#####..##..#####..#####.##....##.....#####.##....##..##..##
""".split()
BANNER_W, BANNER_H = len(BANNER[0]) + 1, 6  # with the shadow
MIN_W, MIN_H = 48, 16
SPIN = "◐◓◑◒"

KEYS = [
    ("Space", "play or pause"), ("N  B", "next, previous"), ("←  →", "back, forward 10 s"), ("↑  ↓", "volume, or move in the queue"),
    ("O", "open a song, playlist or search"), ("Tab", "player or queue"), ("Enter", "play the chosen song"), ("/", "filter the queue"),
    ("Y", "play the chosen song next"), ("X  U", "remove a song, put it back"), ("[  ]", "move a song up or down"), ("W", "save the queue as a playlist"),
    ("F", "favourite"), ("A", "only favourites"), ("S", "shuffle"), ("L", "repeat all, one or off"), ("R", "radio: similar songs follow"),
    ("V", "album, dancer or lyrics"), ("K", "large lyrics"), (",  .", "lyrics later, sooner"), ("T", "change theme"), ("E", "equaliser"), ("I", "real picture or blocks"), ("Z", "party mode"), ("G", "even volume between songs"), ("M", "mute"), ("Q", "quit"),
]


def clock(seconds):
    if seconds is None:
        return "--:--"
    m, s = divmod(int(max(0, seconds)), 60)
    return f"{m // 60}:{m % 60:02}:{s:02}" if m >= 60 else f"{m:02}:{s:02}"


def wrap(text, width, text_width=text_width):
    lines, line = [], ""
    for word in text.split():
        while text_width(word) > width:  # languages without spaces, and very long words
            room = width - (text_width(line) + 1 if line else 0)
            cut, used = 0, 0
            for ch, _ in split(word):
                used += text_width(ch)
                if used > room and (cut or line):  # one letter always goes on an empty line, however narrow
                    break
                cut += len(ch)
            lines.append(f"{line} {word[:cut]}".strip())
            line, word = "", word[cut:]
        if line and text_width(line) + 1 + text_width(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line] if line else lines


def layout(w, h, ratio=2.0):
    """Where everything goes, for any window size. `ratio` is the height of a cell over its width."""
    banner = h >= 30 and w >= BANNER_W + 2
    lead = 1 if h >= 34 else 0  # space above the name
    top = lead + BANNER_H + 1 if banner else 2 if h >= 20 else 1
    ph = min(34, h - top - 2 - (1 if h >= 24 else 0))
    aw = round(ratio * (ph - 2)) + 2
    if aw + 48 > w - 2:
        aw = w - 50
    aw = aw if aw >= 24 else 0
    gap = 2 if aw else 0
    pw = min(70, w - 2 - aw - gap)
    qw = min(64, w - 2 - aw - gap - pw - 2)
    qw = qw if qw >= 38 and aw else 0
    x = (w - aw - gap - pw - (qw + 2 if qw else 0)) // 2
    y = top + max(0, (h - top - 2 - ph) // 2)
    if not aw and h - top - 2 >= 14 + 9:  # narrow but tall: the album goes above the player
        pw = w - 2
        ah = min(round((pw - 2) / ratio) + 2, max(9, h - top - 2 - 17))
        ph = min(18, h - top - 2 - ah)
        y = top + (h - top - 2 - ah - ph) // 2
        return {"banner": banner, "lead": lead, "top": top, "y": y + ah, "h": ph, "art": (1, pw, y, ah), "main": (1, pw), "queue": (0, 0)}
    return {"banner": banner, "lead": lead, "top": top, "y": y, "h": ph, "art": (x, aw, y, ph), "main": (x + aw + gap, pw), "queue": (x + aw + gap + pw + 2, qw)}


class View:
    def __init__(self, app, pictures=None, cell=(10, 20), big=False):
        self.can_big = big  # the terminal has letters of double size
        self.app, self.pictures, self.cell = app, pictures, cell
        self.cache = None
        self.haze = None    # the blurred cover behind the lyrics
        self.scroll = None  # (song, row in the middle of the lyrics)

    def draw(self, w, h):
        app, c = self.app, Canvas(w, h)
        app.zones = []
        self.now = time.time()
        self.big = self.can_big and app.large and not (app.prompt or app.naming or app.help)  # a box may not cover half a letter
        self.p = Palette(app.theme, app.tint)
        if w < MIN_W or h < MIN_H:
            c.center(0, h // 2 - 1, w, "MusicalTerm needs more room", self.p.accent, BOLD)
            c.center(0, h // 2, w, f"{w}×{h} now, {MIN_W}×{MIN_H} needed", self.p.dim)
            return c
        if app.prompt and not app.queue.tracks:
            self.home(c)
            return c
        box = layout(w, h, self.cell[1] / self.cell[0] if self.pictures else 2.0)
        self.header(c, box)
        y, ph = box["y"], box["h"]
        if box["art"][1]:
            ax, aw, ay, ah = box["art"]
            self.side(c, ax, ay, aw, ah)
        x, pw = box["main"]
        if box["queue"][1]:
            self.player(c, x, y, pw, ph)
            self.list(c, box["queue"][0], y, box["queue"][1], ph)
        elif app.panel == "queue":
            self.list(c, x, y, pw, ph)
        else:
            self.player(c, x, y, pw, ph)
        self.footer(c)
        if app.prompt or app.naming:
            self.ask(c)
        if app.help:
            self.keys(c)
        return c

    def glow(self, offset=0.0):
        """The colour of borders and highlights: the theme's, or a slow rainbow in party mode."""
        if self.app.party:
            return rainbow(self.now * 0.06 + offset)
        return self.p.accent

    # ── Top and bottom ───────────────────────────────────────────────────────

    def banner(self, c, y):
        """The name, lit from above, with a shadow. It brightens a little on the beat."""
        app, x = self.app, (c.w - BANNER_W) // 2
        beat = round(app.beat * 3) / 3 * 0.3

        def pixel(i, r):
            face = r < len(BANNER) and i < BANNER_W - 1 and BANNER[r][i] == "#"
            if not face and not (r and i and BANNER[r - 1][i - 1] == "#"):
                return None
            base = rainbow(i / BANNER_W * 0.7 - self.now * 0.06) if app.party else self.p.ramp(i / BANNER_W)
            if not face:
                return mix(base, (16, 16, 19), 0.74)
            return mix(mix(base, (255, 255, 255), max(0.0, 0.35 - r * 0.09) + beat), (0, 0, 0), max(0, r - 5) * 0.055)

        for row in range(BANNER_H):
            for i in range(BANNER_W):
                top, low = pixel(i, row * 2), pixel(i, row * 2 + 1) if row * 2 < len(BANNER) else None
                if top and top == low:
                    c.put(x + i, y + row, "█", top)
                elif top:
                    c.put(x + i, y + row, "▀", top, low)
                elif low:
                    c.put(x + i, y + row, "▄", low)

    def header(self, c, box):
        if box["banner"]:
            self.banner(c, box["lead"])
            return
        text = "♫ M U S I C A L T E R M ♫"
        x = (c.w - len(text)) // 2
        for i, ch in enumerate(text):
            c.put(x + i, 0, ch, rainbow(i / 40 - self.now * 0.06) if self.app.party else self.p.ramp(i / len(text)), style=BOLD)

    def footer(self, c):
        app, y = self.app, c.h - 1
        c.put(0, y - 1, "━" * c.w, mix(self.glow(), (40, 40, 44), 0.55))
        if self.now < app.message_until:
            c.center(1, y, c.w - 2, app.message, self.p.gold, BOLD)
            return
        if app.panel == "queue":
            keys = [("↑↓", "move", None), ("↵", "play", "enter"), ("X", "remove", "x"), ("Y", "play next", "y"), ("[ ]", "reorder", None), ("O", "open", "o"), ("Tab", "player", "tab"), ("/", "filter", "/"),
                    ("W", "save", "w"), ("F", "favourite", "f"), ("A", "favourites", "a"), ("?", "keys", "?"), ("Q", "quit", "q")]
            if app.results is not None:
                keys = [("↵", "play", "enter"), ("Y", "play next", "y"), ("Esc", "back to the queue", "esc"), ("O", "search again", "o"), ("/", "filter", "/"), ("↑↓", "move", None)]
        else:
            keys = [("Space", "pause" if app.track and not app.paused else "play", " "), ("N", "next", "n"), ("O", "open", "o"), ("Tab", "queue", "tab"), ("?", "keys", "?"),
                    ("V", "view", "v"), ("T", "theme", "t"), ("Q", "quit", "q"), ("S", "shuffle", "s"), ("L", "repeat", "l"), ("↑↓", "volume", None),
                    ("←→", "seek", None), ("R", "radio", "r"), ("Z", "party", "z"), ("B", "back", "b")]
        fits, used = [], -3
        for item in keys:
            size = text_width(item[0]) + len(item[1]) + 4
            if used + size <= c.w - 4:
                fits.append(item)
                used += size
        x = (c.w - used) // 2
        for name, what, key in fits:
            start = x
            lit = key and app.hovering(x, y, text_width(name) + 1 + len(what))
            x = c.put(x, y, name, self.glow(), style=BOLD)
            x = c.put(x + 1, y, what, self.p.white if lit else self.p.dim)
            if key:
                app.zones.append((start, y, x - start, 1, ("click",), lambda *_, key=key: app.command(key)))
            x += 3

    # ── Now playing ──────────────────────────────────────────────────────────

    def player(self, c, x, y, w, h):
        app, p, line = self.app, self.p, self.glow(0.15)
        c.box(x, y, w, h, line, "N O W  P L A Y I N G")
        left, inner, end = x + 2, w - 4, x + w - 2
        track = app.track
        n = len(app.queue.tracks)
        count = f"{app.queue.current + 1:02}/{n:02}" if track else f"{n} songs"
        loved = track and track.url in app.favourites
        title = track.title if track else "Nothing playing"
        at = c.put(left, y + 1, "♥ " if loved else "❖ ", p.gold if loved else self.glow(0.3), style=BOLD)
        c.put(at, y + 1, fit(title, end - at - len(count) - 2), p.gold if loved else self.glow(0.3), style=BOLD)
        c.put(end - len(count), y + 1, count, p.dim)
        c.put(at, y + 2, fit(track.artist or ("On this computer" if track.local else "YouTube") if track else "Press Tab to pick a song, or O to open one", inner - 2), p.dim)
        c.rule(x, y + 3, w, line)

        if app.loading:
            state, look = f"{SPIN[app.ticks // 2 % 4]} LOADING", p.dim
        elif not track:
            state, look = "■ STOPPED", p.dim
        else:
            state, look = ("⏸ PAUSED", p.status) if app.paused else ("▶ PLAYING", p.white)
        at = c.put(left, y + 4, state, look, style=BOLD) + 3
        for on, label, colour, key in ((app.queue.shuffle, "⇄ SHUFFLE", p.cyan, "s"),
                                       (app.loop != "off", "↺ REPEAT ONE" if app.loop == "one" else "↺ REPEAT", p.magenta, "l"),
                                       (app.muted, "✕ MUTED" if app.muted else "", p.status, "m"), (app.radio, "◉ RADIO" if app.radio else "", p.green, "r"), (app.party, "★ PARTY" if app.party else "", p.gold, "z")):
            if label and at + len(label) <= end:
                app.zones.append((at, y + 4, len(label), 1, ("click",), lambda *_, key=key: app.command(key)))
                lit = app.hovering(at, y + 4, len(label))
                at = c.put(at, y + 4, label, p.white if lit else colour if on else mix(p.dim, (0, 0, 0), 0.4), style=BOLD if on else 0) + 3
        c.rule(x, y + 5, w, line)

        if not track and app.trouble:
            for i, text in enumerate(wrap(app.trouble, inner)[:3]):
                c.center(left, y + 7 + i, inner, text, p.status, BOLD)
        # From the bottom up, so a short window loses the least important rows first.
        low = y + h - 2
        self.progress(c, left, low, inner)
        c.rule(x, low - 2, w, line)
        self.volume(c, left, low - 3, inner)
        row = low - 4
        if row > y + 6:
            after = app.queue.peek(app.loop) if track and app.loop != "one" else None
            if after is not None:
                at = c.put(left, row, "UP NEXT ", p.dim, style=BOLD)
                c.put(at, row, "› " + fit(app.queue.tracks[after].title, end - at - 2), p.white)
            row -= 1
        if row - 1 > y + 7 and app.view != "lyrics" and app.lyrics:
            i = lyrics.current(app.lyrics, app.sung())
            text = app.lyrics[i][1] if i >= 0 else ""
            if self.big and row - (y + 6) >= 14:  # always the same height, so the bars don't jump
                parts = wrap(text, inner // 2)
                if len(parts) <= 2:
                    for k, part in enumerate(parts):
                        self.large(c, left, row - 2 - len(parts) + k * 2, inner, part, lambda n: p.white)
                else:
                    c.center(left, row - 2, inner, text, p.white, BOLD)
                row -= 6
            else:
                if text:
                    c.center(left, row - 1, inner, f"“{text}”", p.white, BOLD | ITALIC)
                row -= 2
        if app.bars_on and (track or not app.trouble) and row - (y + 6) >= 2:
            self.bars(c, left, y + 6, inner, row - (y + 6))

    def progress(self, c, x, y, w):
        app, p = self.app, self.p
        now, total = app.position(), app.duration()
        part = max(0.0, min(1.0, now / total)) if total else 0.0
        c.put(x, y - 1, clock(now if app.track else None), p.white)
        length = clock(total)
        c.put(x + w - len(length), y - 1, length, p.dim)
        whole = part * w
        for i in range(w):
            colour = rainbow(i / w * 0.6 + self.now * 0.06) if app.party else mix(p.accent, p.magenta, i / max(1, w - 1) * 0.8)
            if i + 1 <= whole:
                c.put(x + i, y, "█", colour)
            elif i < whole:
                c.put(x + i, y, "▏▎▍▌▋▊▉█"[int((whole - i) * 8)], colour, p.faint)
            else:
                c.put(x + i, y, "░", p.faint)
        if total:
            app.zones.append((x, y - 1, w, 2, ("click", "drag"), lambda _, dx, dy: app.goto(total * dx / w)))
        app.zones.insert(0, (0, 0, c.w, c.h, ("wheelup", "wheeldown"), lambda kind, *_: app.set_volume(app.volume + (5 if kind == "wheelup" else -5))))

    def volume(self, c, x, y, w):
        app, p = self.app, self.p
        at = c.put(x, y, f"{'✕' if app.muted else '♪'} {app.volume:3}% ", p.dim if app.muted else self.glow(0.4), style=BOLD)
        size = x + w - at
        fill = round(app.volume / 100 * size)
        for i in range(size):
            c.put(at + i, y, "▰" if i < fill else "▱", (p.dim if app.muted else mix(p.green, p.cyan, i / size)) if i < fill else p.faint)
        app.zones.append((at, y, size, 1, ("click", "drag"), lambda _, dx, dy: app.set_volume(round((dx + 1) / size * 20) * 5)))

    def bars(self, c, x, y, w, h):
        """The equaliser. Six measured bands, drawn as a smooth row of bars."""
        app, p = self.app, self.p
        n = min(32, (w + 1) // 3)
        start = x + (w - n * 3 + 1) // 2
        top = len(app.levels) - 1
        for i in range(n):
            at = i / max(1, n - 1) * top
            k = min(top - 1, int(at))
            t = (1 - math.cos((at - k) * math.pi)) / 2
            level = app.levels[k] * (1 - t) + app.levels[k + 1] * t
            level *= 0.82 + 0.18 * math.sin(i * 2.4 + app.ticks * 0.55)  # neighbours shouldn't move as one block
            high = level * h
            for r in range(h):
                yy = y + h - 1 - r
                height = r / max(1, h - 1)
                colour = rainbow(i / n + r * 0.03 + self.now * 0.06) if app.party else mix(mix(p.green, p.accent, height * 1.6), p.status, height * 1.5 - 0.6)
                if r + 1 <= high:
                    c.put(start + i * 3, yy, "██", colour)
                elif r < high:
                    c.put(start + i * 3, yy, " ▁▂▃▄▅▆▇"[int((high - r) * 8)] * 2, colour)
                elif r == 0:
                    c.put(start + i * 3, yy, "▁▁", p.faint)

    # ── Album, dancer and lyrics ─────────────────────────────────────────────

    def side(self, c, x, y, w, h):
        app = self.app
        edge = rainbow(self.now * 0.06 + 0.5) if app.party else (app.tint or self.p.accent)
        c.box(x, y, w, h, edge, {"album": "A L B U M", "dancer": "D A N C E R", "lyrics": "L Y R I C S"}[app.view] if not app.party or app.view != "dancer" else "P A R T Y")
        app.zones.append((x, y, w, h, ("click",), lambda *_: app.command("v")))
        {"album": self.album, "dancer": self.dancer, "lyrics": self.lyrics}[app.view](c, x + 1, y + 1, w - 2, h - 2)

    def album(self, c, x, y, w, h):
        app = self.app
        if app.cover and self.pictures and app.real_pictures and not app.help and not app.prompt:
            cols, rows = pictures.block(w, h, self.cell)
            c.picture = (app.cover, x + (w - cols) // 2, y + (h - rows) // 2, cols, rows)
            return
        side = min(w, h * 2) // 2 * 2
        if app.cover:
            cols, rows = pictures.block(w, h, self.cell)
            key = (id(app.cover), cols, rows)
            if not self.cache or self.cache[0] != key:
                self.cache = (key, art.pixels(app.cover, cols, rows * 2))
            art.draw(c, x + (w - cols) // 2, y + (h - rows) // 2, cols, self.cache[1])
            return
        px = art.record(side, app.ticks * 0.035 if app.track and not app.paused else 0.1, self.glow(0.2))
        art.draw(c, x + (w - side) // 2, y + (h - side // 2) // 2, side, px)

    def vivid(self):
        """The cover's colour, or the theme's when the cover is close to grey."""
        tint = self.app.tint
        return tint if tint and max(tint) - min(tint) > 60 else self.p.accent

    def large(self, c, x, y, w, text, colour, bg=lambda at: None):
        """One centred line at twice the size. `colour` gives the colour of each letter."""
        at = x + (w - text_width(text) * 2) // 2
        for n, (ch, wide) in enumerate(split(text)):
            c.put_big(at, y, ch, colour(n), bg(at), BOLD)
            at += wide * 2

    def built(self, c, x, y, w, text, colour, bg):
        """The same with letters made of blocks. `bg` takes a column and a row."""
        at = x + (w - letters.width(text) + 1) // 2
        for n, (ch, _) in enumerate(split(text)):
            rows = letters.glyph(ch)
            for r in range(letters.HEIGHT):
                for i, (top, low) in enumerate(zip(rows[r * 2], rows[r * 2 + 1])):
                    if top + low != "..":
                        c.put(at + i, y + r, "█" if top == low else "▀" if top == "#" else "▄", colour(n), bg(at + i, r))
            at += len(rows[0]) + 1

    def blit(self, c, x, y, w, px):
        """Draw rows of pixels, two to a cell. None leaves the cell as it is."""
        for r in range(len(px) // w // 2):
            for i in range(w):
                top, low = px[r * 2 * w + i], px[(r * 2 + 1) * w + i]
                if top and top == low:
                    c.put(x + i, y + r, "█", top)
                elif top:
                    c.put(x + i, y + r, "▀", top, low)
                elif low:
                    c.put(x + i, y + r, "▄", low)

    def dancer(self, c, x, y, w, h):
        app, p = self.app, self.p
        still = app.track is None or app.paused
        beat, since = round(app.beat * 6) / 6, app.ticks - app.last_beat
        if app.party:
            self.blit(c, x, y, w, stage.party(w, h * 2, app.ticks, app.step, since, beat, still, app.levels))
            return
        glow = self.vivid()
        bars = min(5, h // 4) if app.bars_on else 0
        tall = h - bars - (1 if bars else 0)
        for j in range(8):  # notes drift up behind the dancer
            rise = (app.ticks * (0.12 + j * 0.013) + j * 5.7) % max(1, tall - 2)
            fx = x + 3 + (0.1 + j * 0.618) % 1 * (w - 7) + math.sin(j * 2.1 + app.ticks * 0.06) * 2
            fade = min(1.0, rise / 3, (tall - 2 - rise) / 4)
            c.put(int(fx), int(y + tall - 3 - rise), "♪♫♩♬"[j % 4], mix((40, 40, 44), glow if j % 2 else p.dim, fade))
        self.blit(c, x, y, w, stage.solo(w, tall * 2, app.step, since, beat, still, glow, p.white))
        if bars:
            self.bars(c, x + 2, y + h - bars, w - 4, bars)

    def behind(self, w, h):
        """The cover, blurred and dark enough to read over: one colour for each cell."""
        app = self.app
        if not app.cover:
            return None
        key = (id(app.cover), w, h)
        if not self.haze or self.haze[0] != key:
            self.haze = (key, art.haze(app.cover, w, h))
        return self.haze[1]

    def lyrics(self, c, x, y, w, h):
        app, p = self.app, self.p
        haze = self.behind(w, h)
        if haze:
            for i, colour in enumerate(haze):
                c.put(x + i % w, y + i // w, " ", None, colour)

        def write(at, r, ch, colour, style=0):
            c.put(at, y + r, ch, colour, haze[r * w + at - x] if haze else None, style)

        def line(r, text, colour, style=0):
            at = x + (w - text_width(text)) // 2
            for n, (ch, wide) in enumerate(split(text)):
                write(at, r, ch, colour(n) if callable(colour) else colour, style)
                at += wide
        if not app.lyrics:
            text = {"looking": f"{SPIN[app.ticks // 2 % 4]} looking for the words", "none": "No lyrics for this one"}.get(app.lyrics_state, "") if app.track else ""
            line(h // 2, fit(text, w), p.dim)
            return
        timed, position = app.lyrics[0][0] is not None, app.sung()
        now = lyrics.current(app.lyrics, position)
        rows = []  # (line number, text, letters of the line before this row)
        tall = 2 if self.big else letters.HEIGHT
        for i, (_, text) in enumerate(app.lyrics):
            before = 0
            large = []
            if timed and i == now and app.large:
                if self.big:
                    large = wrap(text, (w - 4) // 2)
                elif letters.can(text):
                    large = wrap(text, w - 3, letters.width)
                large = large if len(large) * tall <= max(min(8, h // 2), h * 0.6 if tall > 2 else 0) else []
            for part in large or wrap(text, w - 6) or [""]:
                rows.append((i, part, before))
                if large:
                    rows += [(i, None, 0)] * (tall - 1)  # its lower rows
                before += len(split(part))
            rows.append((None, "", 0))
        if timed:
            mine = [r for r, row in enumerate(rows) if row[0] == max(0, now)]
            goal = (mine[0] + mine[-1]) / 2
        else:  # no timing: scroll with the song
            goal = min(1.0, position / (app.duration() or 1)) * len(rows)
            goal = max(h / 2, min(goal, len(rows) - h / 2)) if len(rows) > h else len(rows) / 2
        # Glide to the next line. After a jump in the song, go straight there.
        if self.scroll and self.scroll[0] == (app.track.url, w) and abs(goal - self.scroll[1]) < h / 2:
            goal = self.scroll[1] + (goal - self.scroll[1]) * 0.35 if abs(goal - self.scroll[1]) > 0.3 else goal
        self.scroll = ((app.track.url, w), goal)
        first = round(goal - h / 2 + 0.5)
        done = lyrics.progress(app.lyrics, now, position) if timed else 0
        bright = mix(self.vivid(), (255, 255, 255), 0.1)

        def dots(r, part):
            line(r, "●  ●  ●", lambda n: mix((95, 95, 102), bright, part * 3 - n // 3), BOLD)
        if timed and now < 0 and app.lyrics[0][0] > 3 and 0 <= -2 - first < h:
            dots(-2 - first, position / app.lyrics[0][0])
        for r in range(h):
            if not 0 <= first + r < len(rows) or rows[first + r][0] is None:
                continue
            i, text, before = rows[first + r]
            if text is None:
                continue
            far = abs(r - (h - 1) / 2) / (h / 2)
            if timed and i == now:
                if not text:
                    dots(r, done)
                    continue
                sung = done * sum(len(split(row[1] or "")) for row in rows if row[0] == i) - before

                def colour(n):
                    lit = rainbow(n / 30 + self.now * 0.1) if app.party else bright
                    return mix((232, 232, 236), lit, sung - n)
                if first + r + 1 < len(rows) and rows[first + r + 1][1] is None:
                    if r + tall > h:
                        pass
                    elif not self.big:
                        self.built(c, x, y + r, w, text, colour, lambda at, k, r=r: haze[(r + k) * w + at - x] if haze else None)
                    else:
                        self.large(c, x, y + r, w, text, colour, lambda at, r=r: haze[r * w + at - x] if haze else None)
                else:
                    line(r, text, colour, BOLD)
                continue
            shade = mix((205, 205, 212) if not timed or i > now else (140, 140, 148), (75, 75, 82), far ** 1.5)
            if timed:
                app.zones.append((x, y + r, w, 1, ("click",), lambda *_, i=i: app.goto(max(0, app.lyrics[i][0] + app.position() - app.sung()))))
                if app.hovering(x, y + r, w):
                    shade = (255, 255, 255)
            line(r, text or ("♪" if timed else ""), shade)

    # ── Queue ────────────────────────────────────────────────────────────────

    def list(self, c, x, y, w, h):
        app, p = self.app, self.p
        shown = app.shown()
        tracks, found = app.listed(), app.results is not None
        n = len(tracks)
        line = self.glow(0.6)
        active = app.panel == "queue"
        c.box(x, y, w, h, line if active else mix(line, (60, 60, 64), 0.6), ("F O U N D  " if found else "Q U E U E  ") + (f"{len(shown)}/{n}" if len(shown) != n else f"{n}"))
        top, room = y + 1, h - 2
        if app.filtering or app.filter or app.only_favourites:
            text = f"/ {app.filter}{'▌' if app.filtering else ''}" if app.filtering or app.filter else "♥ only favourites"
            c.put(x + 2, top, fit(text, w - 4), p.cyan, style=BOLD)
            top, room = top + 1, room - 1
        if not shown:
            text = "No favourites here yet. Press F on a song." if app.only_favourites and not app.filter else "No songs match" if n else "The queue is empty"
            c.center(x + 1, y + h // 2, w - 2, text, p.dim)
            return
        if app.cursor not in shown:
            app.cursor = shown[0]
        at = shown.index(app.cursor)
        app.scroll = max(0, min(max(at - room + 1, min(app.scroll, at)), max(0, len(shown) - room)))
        for r, i in enumerate(shown[app.scroll:app.scroll + room]):
            track, yy = tracks[i], top + r
            playing, chosen = not found and i == app.queue.current and app.track is not None, i == app.cursor and active
            loved = track.url in app.favourites
            length = clock(track.duration) if track.duration else ""
            lit = app.hovering(x + 1, yy, w - 2)
            bg = mix(self.glow(0.6), (0, 0, 0), 0.72 if chosen else 0.86) if chosen or lit else None
            if bg:
                c.put(x + 1, yy, " " * (w - 2), None, bg)
            colour = self.glow(0.6) if playing else p.white if chosen or lit else p.dim
            c.put(x + 2, yy, ("▶" if not app.paused else "⏸") if playing else f"{i + 1:3}", colour if playing else p.dim, bg, BOLD if playing else 0)
            c.put(x + 6, yy, "♥" if loved else " ", p.gold, bg)
            room_for = w - 10 - (len(length) + 1 if length else 0)
            name = fit(track.title, room_for)
            end = c.put(x + 8, yy, name, colour, bg, BOLD if playing or chosen else 0)
            spare = x + 8 + room_for - end - 3
            if track.artist and spare > 7:
                c.put(end + 2, yy, fit(track.artist, spare), mix(p.dim, (30, 30, 34), 0.4), bg)
            c.put(x + w - 2 - len(length), yy, length, p.dim, bg)

        def click(_, dx, dy):
            i = shown[app.scroll + dy] if app.scroll + dy < len(shown) else None
            if i is not None:
                app.choose(i) if i == app.cursor and app.panel == "queue" else (setattr(app, "cursor", i), setattr(app, "panel", "queue"))
        app.zones.append((x + 1, top, w - 2, room, ("click",), click))
        app.zones.append((x, y, w, h, ("wheelup", "wheeldown"), lambda kind, *_: app.move(-3 if kind == "wheelup" else 3)))
        if len(shown) > room:  # scroll mark on the border
            size = max(1, room * room // len(shown))
            pos = round((room - size) * app.scroll / (len(shown) - room))
            for r in range(size):
                c.put(x + w - 1, top + pos + r, "█", line)

    # ── Opening screen, prompt and help ──────────────────────────────────────

    def field(self, c, x, y, w):
        app, p = self.app, self.p
        c.box(x, y, w, 3, self.glow())
        app.zones.append((x, y, w, 3, ("text",), None))
        at = c.put(x + 2, y + 1, "≡ Name › " if app.naming else "♪ Play › ", self.glow(), style=BOLD)
        room = x + w - 3 - at
        if app.busy:
            c.put(at, y + 1, fit(f"{SPIN[app.ticks // 2 % 4]} {app.busy}…", room), p.dim)
        elif app.typed:
            text = app.typed
            while text_width(text) > room - 1:
                text = text[1:]
            end = c.put(at, y + 1, text, p.white)
            c.put(end, y + 1, "▌", self.glow())
        else:
            c.put(at, y + 1, "▌", self.glow())
            c.put(at + 1, y + 1, fit("evening, running, focus" if app.naming else "a song, a singer, a link or a folder", room - 1), mix(p.dim, (0, 0, 0), 0.35))

    def options(self, c, x, y, w, rows):
        app, p = self.app, self.p
        if app.busy or app.naming:
            return
        offers = app.offers()
        first = max(0, min(app.choice - rows + 1, len(offers) - rows))
        for i, offer in enumerate(offers[first:first + rows]):
            label = offer[0]
            on = first + i == app.choice or app.hovering(x, y + i, w)
            c.put(x, y + i, "› " if on else "  ", self.glow(), style=BOLD)
            c.put(x + 2, y + i, fit(label, w - 2), p.white if on else p.dim, style=BOLD if on else 0)
            app.zones.append((x, y + i, w, 1, ("click",), lambda *_, offer=offer: app.take(offer)))

    def home(self, c):
        app, p = self.app, self.p
        offers = min(len(app.offers()), 9)
        big = c.w >= BANNER_W + 2 and c.h >= 20
        room = 0 if not big or c.h < 30 else 10 if c.h >= 38 else 7  # room for the dancer, who stands on the box
        tall = (7 if big else 2) + 1 + room + 3 + 2 + offers
        y = max(0, (c.h - 2 - tall) // 2)
        if big:
            self.banner(c, y)
            y += BANNER_H + 1
        else:
            c.center(0, y, c.w, "♫ M U S I C A L T E R M ♫", self.glow(), BOLD)
            y += 2
        w = min(72, c.w - 4)
        x = (c.w - w) // 2
        if room:
            y += room - 1
            pace = 6 if app.busy else 10
            at, wide = x + w - 26, 22
            for j in range(3):
                rise = (app.ticks * 0.1 + j * 1.8) % 5
                c.put(at + (2, 18, 21)[j], int(y - 1 - rise), "♪♫♩"[j], mix(p.cyan, (30, 30, 34), rise / 5))
            self.blit(c, at, y - room, wide, stage.alone(wide, room * 2, app.ticks // pace, app.ticks % pace, self.glow(), p.white))
        self.field(c, x, y, w)
        if app.prompt_error:
            for i, line in enumerate(wrap(app.prompt_error, w - 4)[:2]):
                c.center(x, y + 3 + i, w, line, p.status, BOLD)
        self.options(c, x + 2, y + 5, w - 4, c.h - y - 8)
        hint = "Esc stop looking" if app.busy else "↑↓ choose   Enter play   Esc quit" if offers else "Enter play   Esc quit"
        c.center(0, c.h - 1, c.w, hint, p.dim)

    def ask(self, c):
        """The prompt over a playing song."""
        app, p = self.app, self.p
        w = min(66, c.w - 4)
        rows = min(8, len(app.offers()), max(0, c.h - 9)) if not app.busy and not app.naming else 0
        h = 7 + rows + (1 if rows else 0)
        x, y = (c.w - w) // 2, max(0, (c.h - h) // 2)
        app.zones = []
        c.clear(x - 1, y, w + 2, h)
        c.box(x, y, w, h, self.glow(), "S A V E  P L A Y L I S T" if app.naming else "O P E N")
        self.field(c, x + 2, y + 1, w - 4)
        if app.prompt_error:
            c.center(x + 2, y + 4, w - 4, app.prompt_error, p.status, BOLD)
        self.options(c, x + 3, y + 5, w - 6, rows)
        c.center(x + 2, y + h - 2, w - 4, "Esc stop looking" if app.busy else "Enter save   Esc go back" if app.naming
                 else "Enter play   Tab add to queue   Esc go back", p.dim)

    def keys(self, c):
        app, p = self.app, self.p
        two = c.w >= 84
        rows = (len(KEYS) + 1) // 2 if two else len(KEYS)
        w, h = min(82 if two else 48, c.w), min(rows + 4, c.h)
        room = h - 4
        app.help_scroll = max(0, min(app.help_scroll, rows - room))
        x, y = (c.w - w) // 2, (c.h - h) // 2
        app.zones = [(0, 0, c.w, c.h, ("click",), lambda *_: setattr(app, "help", False)),
                     (0, 0, c.w, c.h, ("wheelup", "wheeldown"), lambda kind, *_: setattr(app, "help_scroll", app.help_scroll + (1 if kind == "wheeldown" else -1)))]
        c.clear(x - 1, y, w + 2, h)
        c.box(x, y, w, h, self.glow(), "K E Y S")
        for i, (key, what) in enumerate(KEYS):
            col, row = (i // rows, i % rows - app.help_scroll) if two else (0, i - app.help_scroll)
            if 0 <= row < room:
                at = x + 3 + col * 39
                c.put(at, y + 2 + row, key, p.gold, style=BOLD)
                c.put(at + 7, y + 2 + row, what, p.dim, right=x + w - 1)
        if rows > room:
            c.center(x + 1, y + h - 1, w - 2, " ↑↓ more ", p.gold)

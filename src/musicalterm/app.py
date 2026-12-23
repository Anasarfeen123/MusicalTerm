"""What the player does: the queue, playback, keys and background work. Drawing is in view.py."""

import queue
import random
import threading
import time

from . import art, lyrics, sources
from .mpv import BANDS
from .themes import NAMES

LOOPS = ("all", "one", "off")
VIEWS = ("album", "dancer", "lyrics")
FRESH = 3 * 3600  # seconds a resolved YouTube address is trusted


class Queue:
    """The songs, and the order they play in."""

    def __init__(self, tracks=(), current=-1, shuffle=False):
        self.tracks, self.current = list(tracks), current
        self.shuffle, self.upcoming, self.history = shuffle, [], []
        self.deal()

    def deal(self):
        self.upcoming = [i for i in range(len(self.tracks)) if i != self.current]
        random.shuffle(self.upcoming)

    def peek(self, loop="all"):
        """The song after this one, or None at the end. Looking doesn't change the order."""
        n = len(self.tracks)
        if not n:
            return None
        if self.shuffle:
            if not self.upcoming and loop == "all" and n > 1:
                self.deal()
            return self.upcoming[0] if self.upcoming else None
        if self.current + 1 < n:
            return self.current + 1
        return 0 if loop == "all" and n > 1 else None

    def go(self, index, remember=True):
        if remember and self.current >= 0 and index != self.current:
            self.history.append(self.current)
        self.current = index
        if index in self.upcoming:
            self.upcoming.remove(index)

    def previous(self):
        if self.history:
            return self.history.pop()
        return max(0, self.current - 1) if self.tracks else None

    def set_shuffle(self, on):
        self.shuffle = on
        self.deal()


class App:
    def __init__(self, player, store, sources=sources, lyrics=lyrics):
        self.player, self.store, self.sources, self.words = player, store, sources, lyrics
        self.inbox = queue.SimpleQueue()
        self.queue = Queue(shuffle=store.get("shuffle", False))
        self.volume = max(0, min(100, store.get("volume", 70)))
        self.theme = store.get("theme", "ember")
        self.view = store.get("view", "album")
        self.loop = store.get("loop", "all")
        self.bars_on = store.get("bars", True)
        self.real_pictures, self.can_picture = store.get("pictures", True), False
        self.view = self.view if self.view in VIEWS else "album"
        self.theme = self.theme if self.theme in NAMES else "ember"
        self.loop = self.loop if self.loop in LOOPS else "all"
        self.favourites = {t.url: t for t in store.tracks("favourites")}
        self.saved = store.tracks("queue")
        self.recent = [s for s in store.get("recent", []) if isinstance(s, str)][:8]

        self.paused = self.muted = self.party = self.help = self.done = False
        self.busy = ""            # what the player is waiting for
        self.loading = False      # the current song hasn't started yet
        self.track = self.stream = None
        self.plays = self.fails = 0
        self.cover = self.tint = self.cover_url = None
        self.lyrics, self.lyrics_state = [], ""
        self.streams = {}         # address by song; None while it is being looked up
        self.waiting = None       # the song to start when its look-up finishes
        self.panel = "player"     # or "queue"
        self.cursor = self.scroll = 0
        self.filter, self.filtering, self.only_favourites = "", False, False
        self.prompt, self.typed, self.choice, self.prompt_error = True, "", -1, ""
        self.message, self.message_until = "", 0
        self.levels, self.beat, self.step = [0.0] * len(BANDS), 0.0, 0
        self.ticks, self.last_beat = 0, 0
        self.zones = []           # clickable areas from the last drawing
        self.hover = (-1, -1)     # the cell under the mouse
        self.changed = None       # tells the desktop about a new song or state
        self.retried, self.early = False, 0
        self.trouble = ""         # why the music stopped

    # ── Background work ──────────────────────────────────────────────────────

    def post(self, name, data=None):
        """Safe to call from any thread. The main loop picks it up."""
        self.inbox.put((name, data))

    def work(self, job, then):
        def run():
            try:
                result, error = job(), None
            except sources.SourceError as e:
                result, error = None, e
            except Exception as e:  # a surprise in one song must not end the session
                result, error = None, sources.SourceError(f"Something went wrong ({type(e).__name__}).")
            self.post("call", lambda: then(result, error))
        threading.Thread(target=run, daemon=True).start()

    def pump(self):
        while True:
            try:
                name, data = self.inbox.get_nowait()
            except queue.Empty:
                return
            getattr(self, "on_" + name)(data)

    def on_call(self, then): then()
    def on_next(self, _): self.next()
    def on_previous(self, _): self.previous()
    def on_toggle(self, _): self.pause(not self.paused)
    def on_seek(self, seconds): self.seek(seconds)
    def on_goto(self, seconds): self.goto(seconds)
    def on_volume(self, value): self.set_volume(value)
    def on_quit(self, _): self.done = True

    def on_pause(self, on):
        if self.track and on != self.paused:
            self.pause(on)

    def on_mpv(self, event):
        name, data = event
        if name == "loaded":
            self.loading, self.fails, self.retried = False, 0, False
            self.tell_desktop()
        elif name == "ended":
            self.finished()
        elif name == "failed" and self.track and self.stream and self.stream.ready_at and self.early < 5:
            self.early += 1  # YouTube refuses an address for its first few seconds; ask again
            self.start_sound(self.plays, self.stream, 1.0)
        elif name == "failed" and self.track:
            self.streams.pop(self.track.url, None)
            if not self.retried and not self.track.local:
                self.retried = True  # the address may have expired; ask for a new one, once
                self.play(self.queue.current, remember=False, retry=True)
            else:
                self.skip_broken(sources.SourceError("The sound couldn't be played."))
        elif name == "gone":
            try:
                self.player.start()
                self.player.set_volume(self.volume)
                self.player.mute(self.muted)
                if self.track:
                    self.play(self.queue.current, remember=False)
                self.say("mpv stopped, so it was restarted")
            except Exception as error:
                self.track, self.loading = None, False
                self.say(str(error), 30)

    # ── Songs ────────────────────────────────────────────────────────────────

    def open(self, text):
        text = text.strip()
        if not text:
            return
        self.busy, self.prompt_error = "looking for songs", ""
        token = self.search_token = object()

        def then(found, error):
            if self.search_token is not token:
                return
            self.busy = ""
            if error:
                self.prompt, self.prompt_error = True, str(error)
                return
            self.recent = [text] + [r for r in self.recent if r != text][:7]
            self.fill(found.tracks, start=0 if found.kind in ("song", "folder", "playlist") else None)
            if found.kind == "search":
                self.say("Pick a song and press Enter", 6)
                self.look_up(found.tracks[0])
        self.work(lambda: self.sources.find(text), then)

    def cancel_search(self):
        self.search_token, self.busy = None, ""

    def fill(self, tracks, start=None, current=-1):
        """Replace the queue. The song that is playing carries on until another one starts."""
        self.queue = Queue(tracks, current, self.queue.shuffle)
        self.filter, self.filtering, self.only_favourites = "", False, False
        self.cursor, self.scroll, self.prompt, self.typed = max(0, start or 0), 0, False, ""
        self.panel = "queue" if start is None else "player"
        if start is not None:
            self.play(start)

    def play(self, index, remember=True, retry=False):
        if not 0 <= index < len(self.queue.tracks):
            return
        self.queue.go(index, remember)
        track = self.track = self.queue.tracks[index]
        self.cursor, self.loading, self.paused = index, True, False
        if not retry:
            self.plays, self.retried = self.plays + 1, False
            self.cover = self.tint = self.cover_url = None
            self.lyrics, self.lyrics_state = [], "looking"
        self.trouble, self.early = "", 0
        self.stream, play, self.waiting = None, self.plays, None
        self.player.stop()

        def ready(stream, error):
            if self.plays != play or self.track is not track:
                return
            if error:
                self.skip_broken(error)
                return
            self.stream = stream
            self.streams[track.url] = (stream, time.time())
            if stream.duration and not track.duration:
                track.duration = stream.duration
            if stream.artist and not track.artist:
                track.artist = stream.artist
            self.start_sound(play, stream, max(0, stream.ready_at - 1.8 - time.time()))
            self.tell_desktop()
            if not retry:
                self.work(lambda: self.load_cover(track, stream), lambda r, e: self.plays == play and self.show_cover(r, stream))
                self.work(lambda: self.words.find(track, stream.duration), lambda r, e: self.plays == play and self.show_lyrics(r))
        known = self.streams.get(track.url)
        if known and known[0] is None and not retry:
            self.waiting = (track, ready)  # already being looked up
        elif known and time.time() - known[1] < FRESH and not retry:
            ready(known[0], None)
        else:
            self.work(lambda: self.sources.resolve(track), ready)
        self.tell_desktop()

    def start_sound(self, play, stream, wait=0):
        def go():
            if self.plays == play and self.stream is stream:
                self.player.load(stream.url, stream.headers)
                self.player.set_volume(self.volume)
                if self.paused:
                    self.player.pause(True)
        if wait:
            timer = threading.Timer(wait, lambda: self.post("call", go))
            timer.daemon = True
            timer.start()
        else:
            go()

    def load_cover(self, track, stream):
        data = self.sources.cover_bytes(track, stream)
        if not data:
            return None
        image = art.open_cover(data)
        return image, art.tint(image)

    def show_cover(self, result, stream):
        if result:
            self.cover, self.tint = result
            self.cover_url = stream.cover
            self.tell_desktop()

    def show_lyrics(self, lines):
        self.lyrics, self.lyrics_state = lines or [], "" if lines else "none"

    def skip_broken(self, error):
        self.fails += 1
        self.loading = False
        after = self.queue.peek(self.loop)
        if self.fails >= 3 or after is None or "internet" in str(error):
            self.trouble = str(error)
            self.track, self.fails, self.cover, self.tint = None, 0, None, None
            self.tell_desktop()
            return
        self.say(f"Skipped “{self.track.title}”. {error}", 7)
        self.play(after)

    def finished(self):
        if self.loop == "one" and self.track:
            self.play(self.queue.current, remember=False)
            return
        after = self.queue.peek(self.loop)
        if after is None:
            self.track, self.loading = None, False
            self.say("That was the last song", 6)
            self.tell_desktop()
        else:
            self.play(after)

    def fetch_ahead(self):
        """Look up the next song early, so it starts without a wait."""
        after = self.queue.peek(self.loop)
        if after is not None and not self.loading and self.loop != "one" and self.position() >= 8:
            self.look_up(self.queue.tracks[after])

    def look_up(self, track):
        if track.local or track.url in self.streams:
            return
        self.streams[track.url] = (None, 0)

        def then(stream, error):
            if error:
                self.streams.pop(track.url, None)
            else:
                self.streams[track.url] = (stream, time.time())
            if self.waiting and self.waiting[0] is track:
                ready, self.waiting = self.waiting[1], None
                ready(stream, error)
        self.work(lambda: self.sources.resolve(track), then)

    def next(self):
        after = self.queue.peek("all")
        if after is not None:
            self.play(after)

    def previous(self):
        if self.position() > 4 and self.track:
            self.goto(0)
            return
        before = self.queue.previous()
        if before is not None:
            self.play(before, remember=False)

    # ── Controls ─────────────────────────────────────────────────────────────

    def position(self):
        return (self.player.props.get("time-pos") or 0) if self.track else 0

    def duration(self):
        if not self.track:
            return None
        return self.player.props.get("duration") or self.track.duration

    def say(self, text, seconds=3):
        self.message, self.message_until = text, time.time() + seconds

    def tell_desktop(self, seeked=None):
        if self.changed:
            self.changed(seeked)

    def pause(self, on):
        if self.track is None:
            if self.queue.tracks and not on:
                self.play(max(0, self.queue.current))
            return
        self.paused = on
        self.player.pause(on)
        self.tell_desktop()

    def seek(self, seconds):
        if self.track and not self.loading:
            self.player.seek(seconds)
            self.say(f"{'Forward' if seconds > 0 else 'Back'} {abs(round(seconds))} seconds", 1.2)
            self.tell_desktop(max(0, self.position() + seconds))

    def goto(self, seconds):
        if self.track and not self.loading:
            self.player.seek(seconds, "absolute")
            self.tell_desktop(seconds)

    def set_volume(self, value):
        self.volume = max(0, min(100, value))
        self.player.set_volume(self.volume)
        if self.muted:
            self.mute(False)
        self.tell_desktop()

    def mute(self, on):
        self.muted = on
        self.player.mute(on)

    def favourite(self):
        shown = self.shown()
        track = self.queue.tracks[self.cursor] if self.panel == "queue" and self.cursor in shown else self.track
        if not track:
            return
        if self.favourites.pop(track.url, None):
            self.say("Removed from favourites")
        else:
            self.favourites[track.url] = track
            self.say("♥ Added to favourites")

    def shown(self):
        """Queue positions that pass the filter."""
        needle = self.filter.lower().strip()
        return [i for i, t in enumerate(self.queue.tracks)
                if (not self.only_favourites or t.url in self.favourites) and (not needle or needle in f"{t.title} {t.artist}".lower())]

    def move(self, by):
        shown = self.shown()
        if shown:
            at = shown.index(self.cursor) if self.cursor in shown else 0
            self.cursor = shown[max(0, min(len(shown) - 1, at + by))]

    # ── The opening screen ───────────────────────────────────────────────────

    def offers(self):
        """Things to pick on the opening screen, as (label, action)."""
        out = []
        if self.saved and not self.queue.tracks:
            at = min(self.store.get("current", 0), len(self.saved) - 1)
            more = f" and {len(self.saved) - 1} more" if len(self.saved) > 1 else ""
            out.append((f"▶ Carry on with {self.saved[at].title}{more}", lambda: self.fill(self.saved, start=max(0, at))))
        if self.favourites:
            n = len(self.favourites)
            out.append((f"♥ Play your favourites ({n} song{'s' if n > 1 else ''})", lambda: self.fill(list(self.favourites.values()), start=0)))
        out += [(f"↺ {text}", lambda text=text: self.open(text)) for text in self.recent[:5]]
        return out

    # ── Input ────────────────────────────────────────────────────────────────

    def key(self, event):
        if event == "ctrl-c":
            self.done = True
        elif isinstance(event, tuple) and event[0] == "mouse":
            self.mouse(*event[1:])
        elif self.help:
            self.help = event not in ("?", "q", "esc", "enter")
        elif self.prompt:
            self.prompt_key(event)
        elif self.filtering:
            self.filter_key(event)
        else:
            text = event[1] if isinstance(event, tuple) else None
            if text:  # something pasted while a song is playing
                self.prompt, self.typed, self.prompt_error, self.choice = True, text, "", -1
            else:
                self.command(event)

    def _edit(self, text, event):
        if isinstance(event, tuple):
            return text + event[1]
        if event == "backspace":
            return text[:-1]
        if event == "ctrl-u":
            return ""
        if event == "ctrl-w":
            return text.rstrip().rpartition(" ")[0]
        return text + event if len(event) == 1 else text

    def prompt_key(self, event):
        offers = self.offers() if not self.typed else []
        if event == "esc":
            if self.busy:
                self.cancel_search()
            elif self.queue.tracks:
                self.prompt, self.typed, self.prompt_error = False, "", ""
            elif self.typed:
                self.typed = ""
            else:
                self.done = True
        elif self.busy:
            return
        elif event == "enter":
            if self.typed.strip():
                self.open(self.typed)
            elif 0 <= self.choice < len(offers):
                self.prompt_error = ""
                offers[self.choice][1]()
        elif event in ("down", "tab"):
            self.choice = min(len(offers) - 1, self.choice + 1)
        elif event in ("up", "backtab"):
            self.choice = max(-1, self.choice - 1)
        else:
            self.typed, self.choice, self.prompt_error = self._edit(self.typed, event), -1, ""

    def filter_key(self, event):
        if event in ("enter", "down", "up", "tab"):
            self.filtering = False
        elif event == "esc":
            self.filtering, self.filter = False, ""
        else:
            self.filter = self._edit(self.filter, event)
        shown = self.shown()
        if shown and self.cursor not in shown:
            self.cursor = shown[0]

    def command(self, event):
        key = event.lower() if len(event) == 1 else event
        listing = self.panel == "queue"
        if key == "q":
            self.done = True
        elif key == "?":
            self.help = True
        elif key in (" ", "p"):
            self.pause(not self.paused if self.track else False)
        elif key == "n":
            self.next()
        elif key == "b":
            self.previous()
        elif key == "left":
            self.seek(-10)
        elif key == "right":
            self.seek(10)
        elif key in ("+", "=") or key == "up" and not listing:
            self.set_volume(self.volume + 5)
        elif key in ("-", "_") or key == "down" and not listing:
            self.set_volume(self.volume - 5)
        elif key in ("up", "down", "pageup", "pagedown", "home", "end"):
            self.move({"up": -1, "down": 1, "pageup": -10, "pagedown": 10, "home": -10**6, "end": 10**6}[key])
        elif key == "enter" and listing:
            if self.cursor in self.shown():
                self.fails = 0
                self.play(self.cursor)
                self.panel = "player"
        elif key == "tab":
            self.panel = "player" if listing else "queue"
            if not listing and self.queue.current >= 0:
                self.cursor = self.queue.current
        elif key == "esc" and listing:
            if self.filter or self.only_favourites:
                self.filter, self.only_favourites = "", False
            else:
                self.panel = "player"
        elif key == "/":
            self.panel, self.filtering, self.filter = "queue", True, ""
        elif key == "o":
            self.prompt, self.typed, self.choice, self.prompt_error = True, "", -1, ""
        elif key == "m":
            self.mute(not self.muted)
        elif key == "s":
            self.queue.set_shuffle(not self.queue.shuffle)
            self.say("Shuffle on: every song plays once" if self.queue.shuffle else "Shuffle off")
        elif key == "l":
            self.loop = LOOPS[(LOOPS.index(self.loop) + 1) % 3]
            self.say({"all": "Repeating the whole queue", "one": "Repeating this song", "off": "Stopping after the last song"}[self.loop])
        elif key == "v":
            self.view = VIEWS[(VIEWS.index(self.view) + 1) % 3]
        elif key == "t":
            self.theme = NAMES[(NAMES.index(self.theme) + 1) % len(NAMES)]
            self.say(f"Theme: {self.theme}" + (" (colours from the cover)" if self.theme == "album" else ""))
        elif key == "e":
            self.bars_on = not self.bars_on
        elif key == "i":
            self.real_pictures = not self.real_pictures
            self.view = "album"
            self.say(("Real picture" if self.real_pictures else "Picture in blocks") if self.can_picture
                     else "This terminal can't show real pictures. Kitty, Ghostty, WezTerm, iTerm2 and foot can.")
        elif key == "z":
            self.party = not self.party
            self.say("★ Party mode ★" if self.party else "Party's over")
        elif key == "f":
            self.favourite()
        elif key == "a":
            self.panel, self.only_favourites = "queue", not self.only_favourites
            shown = self.shown()
            self.cursor = shown[0] if shown and self.cursor not in shown else self.cursor

    def under(self, x, y, kinds):
        """The clickable area at a cell."""
        for zone in reversed(self.zones):
            if zone[4][0] in kinds and zone[0] <= x < zone[0] + zone[2] and zone[1] <= y < zone[1] + zone[3]:
                return zone
        return None

    def hovering(self, x, y, w, h=1):
        return x <= self.hover[0] < x + w and y <= self.hover[1] < y + h

    def pointer(self):
        """The mouse pointer that says what a click here would do."""
        zone = self.under(*self.hover, ("click", "text"))
        if self.busy and (self.prompt or zone is None):
            return "progress"
        if zone is None:
            return "default"
        return "text" if zone[4][0] == "text" else "ew-resize" if "drag" in zone[4] else "pointer"

    def mouse(self, kind, x, y):
        self.hover = (x, y)
        for zx, zy, zw, zh, kinds, action in reversed(self.zones):
            if kind in kinds and zx <= x < zx + zw and zy <= y < zy + zh:
                action(kind, x - zx, y - zy)
                return

    # ── Movement ─────────────────────────────────────────────────────────────

    def tick(self):
        """Once per frame: follow the music and prepare what comes next."""
        self.ticks += 1
        playing = self.track is not None and not self.paused and not self.loading
        if playing:
            self.player.ask_levels()
        heard = self.player.levels if playing else None
        if heard is None and playing and not self.player.metering:  # this mpv can't measure sound: bounce anyway
            heard = [random.random() * (1.0 if 0 < i < 4 else 0.6) for i in range(len(BANDS))] if self.ticks % 6 == 0 else self.levels
        bass = self.levels[0]
        for i in range(len(BANDS)):
            goal = heard[i] if heard else 0.0
            self.levels[i] += (goal - self.levels[i]) * (0.75 if goal > self.levels[i] else 0.28)
        self.beat *= 0.8
        # The dancer changes pose on the beat, or after a moment if the music has no clear beat.
        jump = self.levels[0] - bass
        if playing and (jump > 0.07 and self.ticks - self.last_beat > 3 or self.ticks - self.last_beat > 10):
            self.beat = max(self.beat, min(1.0, 0.4 + jump * 3))
            self.last_beat, self.step = self.ticks, self.step + 1
        if self.ticks % 20 == 0 and playing:
            self.fetch_ahead()

    def save(self):
        self.store.save(volume=self.volume, theme=self.theme, view=self.view, loop=self.loop, bars=self.bars_on, pictures=self.real_pictures, shuffle=self.queue.shuffle,
                        recent=self.recent, favourites=[t.save() for t in self.favourites.values()],
                        **({"queue": [t.save() for t in self.queue.tracks], "current": max(0, self.queue.current)} if self.queue.tracks else {}))

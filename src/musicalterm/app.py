"""What the player does: the queue, playback, keys and background work. Drawing is in view.py."""

import queue
import random
import re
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

    def _renumber(self, new):
        """Songs have moved. `new` turns an old position into the new one, or None if the song is gone."""
        self.current = -1 if self.current < 0 else new(self.current)
        self.upcoming = [i for i in map(new, self.upcoming) if i is not None]
        self.history = [i for i in map(new, self.history) if i is not None]

    def insert(self, at, tracks, soon=False):
        """Add songs at a position. With shuffle on they are dealt in at random, or next if `soon`."""
        n = len(tracks)
        self.tracks[at:at] = tracks
        self._renumber(lambda i: i + n if i >= at else i)
        added = list(range(at, at + n))
        if soon:
            self.upcoming[:0] = added
        else:
            for i in added:
                self.upcoming.insert(random.randint(0, len(self.upcoming)), i)

    def remove(self, at):
        """Take a song out. If it is the current one, the song before it becomes current, so the next one follows."""
        track = self.tracks.pop(at)
        was = self.current
        self._renumber(lambda i: None if i == at else i - (i > at))
        if was == at:
            self.current = at - 1
        return track

    def move(self, at, to):
        self.tracks.insert(to, self.tracks.pop(at))

        def new(i):
            if i == at:
                return to
            i -= i > at
            return i + (i >= to)
        self._renumber(new)

    def soon(self, at):
        """Play this song next. Returns its new position."""
        if self.shuffle:
            self.upcoming = [at] + [i for i in self.upcoming if i != at]
            return at
        to = self.current + 1 if at > self.current else self.current
        self.move(at, to)
        return to

    def left(self):
        """How many songs are still to come."""
        return len(self.upcoming) if self.shuffle else len(self.tracks) - 1 - self.current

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
        self.even = store.get("even", True)
        self.radio, self.tuning, self.rest = store.get("radio", False), False, 0
        self.large = store.get("large", True)  # the line being sung
        self.timing = {url: s for url, s in store.get("timing", {}).items() if isinstance(s, (int, float))}
        self.playlists = {name: found for name in store.get("playlists", {}) if (found := store.playlist(name))}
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
        self.results = None       # songs found while a queue is already playing
        self.over = False         # the current song has just ended
        self.lined = None         # the song mpv will play by itself after this one
        self.removed = None       # (position, song), for undo
        self.naming = False       # typing a name for a playlist
        self.doomed = None        # the playlist that a second Delete removes
        self.help_scroll = 0
        self.levels, self.beat, self.step = [0.0] * len(BANDS), 0.0, 0
        self.ticks, self.last_beat = 0, 0
        self.before_party = "dancer"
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
            self.lined = None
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

    def open(self, text, add=False):
        """Find songs and play them, or with `add`, put them at the end of the queue."""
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
            if found.kind == "search" and self.queue.tracks:
                self.show_results(found.tracks)
                self.look_up(found.tracks[0])
                return
            if add and self.queue.tracks:
                self.add(found.tracks)
                return
            self.fill(found.tracks, start=0 if found.kind in ("song", "folder", "playlist") else None)
            if found.kind == "search":
                self.say("Pick a song and press Enter", 6)
                self.look_up(found.tracks[0])
        self.work(lambda: self.sources.find(text), then)

    def cancel_search(self):
        self.search_token, self.busy = None, ""

    def show_results(self, tracks):
        self.results, self.prompt, self.typed, self.panel = tracks, False, "", "queue"
        self.filter, self.filtering, self.only_favourites, self.cursor, self.scroll = "", False, False, 0, 0

    def close_results(self):
        self.results, self.filter, self.only_favourites = None, "", False
        self.cursor, self.scroll = max(0, self.queue.current), 0

    def listed(self):
        """The songs the list is showing."""
        return self.queue.tracks if self.results is None else self.results

    def add(self, tracks):
        self.queue.insert(len(self.queue.tracks), list(tracks))
        self.prompt, self.typed = False, ""
        self.say(f"Added {len(tracks)} songs to the end of the queue" if len(tracks) != 1 else f"Added “{tracks[0].title}” to the end of the queue")

    def choose(self, index):
        """Enter on a song in the list."""
        self.fails = 0
        if self.results is not None:
            track, at = self.results[index], self.queue.current + 1
            self.close_results()
            self.queue.insert(at, [track], soon=True)
            index = at
        self.play(index)
        self.panel = "player"

    def play_soon(self, index):
        if self.results is not None:
            track = self.results[index]
            self.queue.insert(self.queue.current + 1, [track], soon=True)
        elif index == self.queue.current:
            return
        else:
            track = self.queue.tracks[index]
            to = self.queue.soon(index)
            self.cursor = index if to != index and index + 1 < len(self.queue.tracks) else to
        self.say(f"Next: “{track.title}”")

    def take_out(self, index):
        if self.results is not None or not 0 <= index < len(self.queue.tracks):
            return
        playing = index == self.queue.current and self.track is not None
        self.removed = (index, self.queue.remove(index))
        self.cursor = max(0, min(index, len(self.queue.tracks) - 1))
        self.say(f"Removed “{self.removed[1].title}”. U puts it back", 5)
        if not self.queue.tracks:
            self.saved = []
        if playing:
            after = self.queue.peek("all") if self.queue.tracks else None
            if after is None and self.queue.tracks:
                after = 0
            if after is None:
                self.halt()
            else:
                self.play(after, remember=False)

    def put_back(self):
        if self.removed and self.results is None:
            index, track = self.removed
            index = min(index, len(self.queue.tracks))
            self.queue.insert(index, [track])
            self.cursor, self.removed = index, None
            self.say(f"Put back “{track.title}”")

    def shift(self, by):
        """Move the chosen song up or down the queue."""
        if self.results is not None:
            return
        if self.filter or self.only_favourites:
            self.say("Clear the filter first (Esc) to move songs")
            return
        to = self.cursor + by
        if 0 <= self.cursor < len(self.queue.tracks) and 0 <= to < len(self.queue.tracks):
            self.queue.move(self.cursor, to)
            self.cursor = to

    # ── Radio ────────────────────────────────────────────────────────────────

    def tune(self):
        """Radio: before the queue runs out, add songs like the current one."""
        if not self.radio or self.tuning or not self.track or self.loop == "one" or self.queue.left() > 1 or time.time() < self.rest:
            return
        self.tuning, into, seed = True, self.queue, self.track

        def words(text):
            return set(re.findall(r"[^\W_]+", text.lower()))

        def same(old, new):
            """Whether two entries are one song, such as "Song" by Singer and "Singer - Song (Live 1999)"."""
            title, artist = lyrics.guess(old.title, old.artist)
            title, rest = words(title), words(f"{new.title} {new.artist}")
            return bool(title) and title <= rest and (len(title) > 2 or bool(words(artist) & rest) or title == words(lyrics.guess(new.title, "")[0]))

        def then(tracks, error):
            self.tuning = False
            if not self.radio or self.queue is not into:
                return
            fresh = []
            for track in tracks or []:
                if not any(old.url == track.url or same(old, track) for old in into.tracks[-200:] + fresh):
                    fresh.append(track)
            if fresh:
                into.insert(len(into.tracks), fresh[:10])
                self.say(f"Radio added {len(fresh[:10])} songs like “{seed.title}”", 4)
            else:
                self.rest = time.time() + 60
                self.say(f"Radio: {error}" if error else "Radio found nothing new for this song", 6)
        self.work(lambda: self.sources.similar(seed), then)

    # ── Lyrics ───────────────────────────────────────────────────────────────

    def sung(self):
        """The position in the lyrics: where the song is, moved by the listener's own correction."""
        return self.position() + (self.timing.get(self.track.url, 0) if self.track else 0)

    def shift_lyrics(self, by):
        if not self.track or not self.lyrics or self.lyrics[0][0] is None:
            self.say("There are no timed lyrics to move")
            return
        shift = round(self.timing.pop(self.track.url, 0) + by, 2)
        if shift:
            self.timing[self.track.url] = shift
        self.say(f"Lyrics {abs(shift):g} s {'sooner' if shift > 0 else 'later'} for this song" if shift else "Lyrics as they were made")

    def halt(self):
        """Nothing left to play."""
        self.plays += 1
        self.player.stop()
        self.track = self.stream = self.lined = self.cover = self.tint = None
        self.lyrics, self.loading, self.paused = [], False, False
        self.tell_desktop()

    # ── Playlists ────────────────────────────────────────────────────────────

    def save_playlist(self, name):
        name = " ".join(name.split())[:60]
        if name and self.queue.tracks:
            new = name not in self.playlists
            self.playlists[name] = list(self.queue.tracks)
            self.naming, self.typed = False, ""
            self.say(f"{'Saved' if new else 'Replaced'} “{name}”. Press O to find it", 5)
            self.save()

    def delete_playlist(self, name):
        if self.doomed == name:
            del self.playlists[name]
            self.doomed, self.choice = None, -1
            self.save()
        else:
            self.doomed = name

    def fill(self, tracks, start=None, current=-1):
        """Replace the queue. The song that is playing carries on until another one starts."""
        self.queue = Queue(tracks, current, self.queue.shuffle)
        self.filter, self.filtering, self.only_favourites, self.results, self.removed = "", False, False, None, None
        self.cursor, self.scroll, self.prompt, self.typed = max(0, start or 0), 0, False, ""
        self.panel = "queue" if start is None else "player"
        if start is not None:
            self.play(start)

    def play(self, index, remember=True, retry=False, going=None):
        """Start a song. `going` is its stream if mpv has already moved on to it by itself."""
        if not 0 <= index < len(self.queue.tracks):
            return
        self.queue.go(index, remember)
        track = self.track = self.queue.tracks[index]
        self.loading, self.paused, self.lined = True, False, None
        if self.results is None:
            self.cursor = index
        if not retry:
            self.plays, self.retried = self.plays + 1, False
            self.cover = self.tint = self.cover_url = None
            self.lyrics, self.lyrics_state = [], "looking"
        self.trouble, self.early = "", 0
        self.stream, play, self.waiting = None, self.plays, None
        if not going and not self.over:  # a song that has ended may still have its last moment to sound
            self.player.stop()
        self.over = False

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
            if not going:
                self.start_sound(play, stream, max(0, stream.ready_at - 1.8 - time.time()))
            self.tell_desktop()
            if not retry:
                self.work(lambda: self.load_cover(track, stream), lambda r, e: self.plays == play and self.show_cover(r, stream))
                self.work(lambda: self.words.find(track, stream.duration), lambda r, e: self.plays == play and self.show_lyrics(r))
        known = self.streams.get(track.url)
        if going:
            ready(going, None)
        elif known and known[0] is None and not retry:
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
        self.over = True
        after = self.queue.current if self.loop == "one" and self.track else self.queue.peek(self.loop)
        if self.lined and after is not None and self.queue.tracks[after] is self.lined[0]:
            self.play(after, going=self.lined[1])
        elif after is None:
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

    def line_up(self):
        """Near the end of a song, hand mpv the next one so there is no gap. Take it back if the plan changes."""
        after = self.queue.current if self.loop == "one" else self.queue.peek(self.loop)
        track = self.queue.tracks[after] if after is not None else None
        if self.lined:
            if track is not self.lined[0]:
                self.lined = None
                self.player.unline()
            return
        left = (self.duration() or 0) - self.position()
        if track is None or not 0.5 < left < 20:
            return
        if track.local:
            try:
                stream = self.sources.resolve(track)
            except sources.SourceError:
                return  # it will be explained and skipped when its turn comes
        else:
            stream, when = self.streams.get(track.url) or (None, 0)
            if not stream or time.time() - when > FRESH or stream.ready_at > time.time():
                return
        self.lined = (track, stream)
        self.player.line_up(stream.url, stream.headers)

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
        track = self.listed()[self.cursor] if self.panel == "queue" and self.cursor in shown else self.track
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
        return [i for i, t in enumerate(self.listed())
                if (not self.only_favourites or t.url in self.favourites) and (not needle or needle in f"{t.title} {t.artist}".lower())]

    def move(self, by):
        shown = self.shown()
        if shown:
            at = shown.index(self.cursor) if self.cursor in shown else 0
            self.cursor = shown[max(0, min(len(shown) - 1, at + by))]

    # ── The opening screen ───────────────────────────────────────────────────

    def offers(self):
        """Things to pick on the opening screen, as (label, what it plays, where it starts, playlist name)."""
        typed = self.typed.lower().strip()
        out = []
        if self.saved and not self.queue.tracks and not typed:
            at = max(0, min(self.store.get("current", 0), len(self.saved) - 1))
            more = f" and {len(self.saved) - 1} more" if len(self.saved) > 1 else ""
            out.append((f"▶ Carry on with {self.saved[at].title}{more}", self.saved, at, None))
        if self.favourites and not typed:
            n = len(self.favourites)
            out.append((f"♥ Play your favourites ({n} song{'s' if n > 1 else ''})", list(self.favourites.values()), 0, None))
        for name, tracks in sorted(self.playlists.items(), key=lambda item: item[0].lower()):
            if typed in name.lower():
                label = f"Press Delete again to remove {name}" if name == self.doomed else f"{name} ({len(tracks)} song{'s' if len(tracks) > 1 else ''})"
                out.append((f"≡ {label}", tracks, 0, name))
        if not typed:
            out += [(f"↺ {text}", text, 0, None) for text in self.recent[:5]]
        return out

    def take(self, offer, add=False):
        _, what, start, _ = offer
        self.prompt_error, self.choice = "", -1
        if isinstance(what, str):
            self.open(what, add)
        elif add and self.queue.tracks:
            self.add(what)
        else:
            self.fill(what, start=start)

    # ── Input ────────────────────────────────────────────────────────────────

    def key(self, event):
        if event == "ctrl-c":
            self.done = True
        elif isinstance(event, tuple) and event[0] == "mouse":
            self.mouse(*event[1:])
        elif self.help:
            if event in ("down", "up"):
                self.help_scroll = max(0, self.help_scroll + (1 if event == "down" else -1))
            else:
                self.help = event not in ("?", "q", "esc", "enter")
        elif self.naming:
            if event == "esc":
                self.naming, self.typed = False, ""
            elif event == "enter":
                self.save_playlist(self.typed)
            else:
                self.typed = self._edit(self.typed, event)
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
        offers = self.offers()
        if event != "delete":
            self.doomed = None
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
        elif event == "enter" or event == "tab" and self.queue.tracks:
            if 0 <= self.choice < len(offers):
                self.take(offers[self.choice], add=event == "tab")
            elif self.typed.strip():
                self.open(self.typed, add=event == "tab")
        elif event == "delete":
            if 0 <= self.choice < len(offers) and offers[self.choice][3]:
                self.delete_playlist(offers[self.choice][3])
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
            self.help, self.help_scroll = True, 0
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
                self.choose(self.cursor)
        elif key in ("x", "delete") and listing:
            if self.cursor in self.shown():
                self.take_out(self.cursor)
        elif key == "u":
            self.put_back()
        elif key == "y" and listing:
            if self.cursor in self.shown():
                self.play_soon(self.cursor)
        elif key in ("shift-up", "[") and listing:
            self.shift(-1)
        elif key in ("shift-down", "]") and listing:
            self.shift(1)
        elif key == "w":
            if self.queue.tracks:
                self.naming, self.typed = True, ""
        elif key == "g":
            self.even = not self.even
            self.player.set_even(self.even)
            self.say("Even volume on: every song is equally loud" if self.even else "Even volume off: songs play as they were made")
        elif key == "tab":
            self.panel = "player" if listing else "queue"
            if not listing and self.queue.current >= 0 and self.results is None:
                self.cursor = self.queue.current
        elif key == "esc" and listing:
            if self.filter or self.only_favourites:
                self.filter, self.only_favourites = "", False
            elif self.results is not None:
                self.close_results()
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
        elif key == "r":
            self.radio, self.rest = not self.radio, 0
            if self.radio and self.loop == "one":
                self.loop = "all"
            self.say("Radio on: similar songs follow when the queue runs out" if self.radio else "Radio off")
        elif key == ",":
            self.shift_lyrics(-0.25)
        elif key == ".":
            self.shift_lyrics(0.25)
        elif key == "k":
            self.large = not self.large
            self.say("The line being sung is large" if self.large else "All lyrics are the same size")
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
            if self.party:  # the party has its own stage; afterwards, go back to what was showing
                self.before_party, self.view = self.view, "dancer"
            elif self.view == "dancer":
                self.view = self.before_party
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
            self.tune()
            self.fetch_ahead()
        if self.ticks % 5 == 0 and playing:
            self.line_up()

    def save(self):
        self.store.save(volume=self.volume, theme=self.theme, view=self.view, loop=self.loop, bars=self.bars_on, pictures=self.real_pictures, even=self.even, radio=self.radio, large=self.large,
                        timing=dict(list(self.timing.items())[-500:]), shuffle=self.queue.shuffle,
                        recent=self.recent, favourites=[t.save() for t in self.favourites.values()],
                        playlists={name: [t.save() for t in tracks] for name, tracks in self.playlists.items()},
                        queue=[t.save() for t in self.queue.tracks or self.saved],
                        **({"current": max(0, self.queue.current)} if self.queue.tracks else {}))

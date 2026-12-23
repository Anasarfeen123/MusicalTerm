"""Records the player for the website: its real drawing code, fed the sound levels mpv measured in the demo song.

    python tools/record_demo.py SONG.mp3 [--levels levels.json]

Needs the package installed and mpv. SONG.lrc must sit beside the song. Writes site/demo/*.json, one per view, theme and size.
"""

import argparse
import json
import random
import time
from bisect import bisect_right
from pathlib import Path

from musicalterm import art, lyrics, sources, themes, view
from musicalterm.app import App, Queue
from musicalterm.mpv import Mpv
from musicalterm.screen import encode
from musicalterm.store import Store

FPS = 15
SIZES = {"wide": (112, 32), "tall": (48, 42)}
OUT = Path(__file__).parent.parent / "site" / "demo"


def measure(song):
    events, out = [], []
    player = Mpv(lambda name, data: events.append(name), extra=["--ao=null"])
    player.start()
    player.load(str(song))
    while "ended" not in events and "failed" not in events:
        player.ask_levels()
        time.sleep(1 / FPS)
        out.append((player.props.get("time-pos") or 0, player.levels, player.props.get("duration")))
    player.close()
    return out


class Replay:
    """Stands in for mpv, repeating what was measured."""
    metering = True

    def __init__(self, log):
        self.log, self.times, self.props, self.levels = log, [row[0] for row in log], {}, None

    def at(self, t):
        self.levels = self.log[max(0, bisect_right(self.times, t) - 1)][1]
        self.props = {"time-pos": t, "duration": self.log[len(self.log) // 2][2]}

    def __getattr__(self, name):
        return lambda *_: None


def record(song, log, name, theme, size):
    clock = [0.0]
    view.time = type("Clock", (), {"time": staticmethod(lambda: clock[0])})
    random.seed(1)
    player = Replay(log)
    app = App(player, Store("/nonexistent/state.json"))
    app.queue = Queue([song, sources.Track("Orbital", "", "OS Plays", 41), sources.Track("Ledger", "", "OS Plays", 40)], 0)
    app.track, app.prompt, app.theme = song, False, theme
    app.view, app.party = ("dancer", True) if name == "party" else (name, False)
    app.fetch_ahead = lambda: None
    app.cover = art.open_cover(sources.cover_bytes(song))
    app.tint = art.tint(app.cover)
    app.lyrics = lyrics.find(song)
    eye = view.View(app, "kitty", (10, 20))
    frames, old, picture = [], None, None
    for i in range(int(song.duration * FPS)):
        clock[0] = i / FPS
        player.at(clock[0])
        app.tick()
        new = eye.draw(*size)
        frames.append(encode(old, new))
        old, picture = new, new.picture and new.picture[1:]
    return {"w": size[0], "h": size[1], "fps": FPS, "picture": picture, "frames": frames}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("song", type=Path)
    parser.add_argument("--levels", type=Path)
    args = parser.parse_args()
    log = json.loads(args.levels.read_text()) if args.levels else measure(args.song)
    song = sources.find(str(args.song.resolve())).tracks[0]
    OUT.mkdir(parents=True, exist_ok=True)
    for label, size in SIZES.items():
        for name, theme in [("party", "ember")] + [(v, t) for v in ("album", "dancer", "lyrics") for t in themes.NAMES]:
            file = OUT / (f"{label}-party.json" if name == "party" else f"{label}-{name}-{theme}.json")
            file.write_text(json.dumps(record(song, log, name, theme, size), ensure_ascii=False, separators=(",", ":")), "utf-8")


if __name__ == "__main__":
    main()

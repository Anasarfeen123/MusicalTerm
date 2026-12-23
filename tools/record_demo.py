"""Records the player for the website: its real drawing code, fed the sound levels mpv measured in the demo songs.

    python tools/record_demo.py              writes site/demo/*.json, one per song, view, theme and size
    python tools/record_demo.py --measure    listens to the songs again first (needs mpv)

site/demo/songs.json lists the songs. Each NAME.mp3 is a passage of a longer recording that begins `start` seconds in.
"""

import argparse
import json
import random
import time
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from musicalterm import art, lyrics, themes, view
from musicalterm.app import App, Queue
from musicalterm.mpv import Mpv
from musicalterm.screen import encode
from musicalterm.sources import Track
from musicalterm.store import Store

FPS = 15
SIZES = {"wide": (112, 32), "tall": (48, 42)}
OUT = Path(__file__).parent.parent / "site" / "demo"
SONGS = json.loads((OUT / "songs.json").read_text("utf-8"))


def measure(name):
    events, out = [], []
    player = Mpv(lambda event, data: events.append(event), extra=["--ao=null"])
    player.start()
    player.load(str(OUT / f"{name}.mp3"))
    while "ended" not in events and "failed" not in events:
        player.ask_levels()
        time.sleep(1 / FPS)
        out.append([round(player.props.get("time-pos") or 0, 3), player.levels and [round(v, 3) for v in player.levels]])
    player.close()
    (OUT / f"{name}.levels.json").write_text(json.dumps(out, separators=(",", ":")))


class Replay:
    """Stands in for mpv, repeating what was measured."""
    metering = True

    def __init__(self, log, song):
        self.log, self.times, self.song, self.props, self.levels = log, [row[0] for row in log], song, {}, None

    def at(self, t):
        self.levels = self.log[max(0, bisect_right(self.times, t) - 1)][1]
        self.props = {"time-pos": self.song["start"] + t, "duration": self.song["duration"]}

    def __getattr__(self, name):
        return lambda *_: None


def record(number, name, theme, label):
    song, size = SONGS[number], SIZES[label]
    clock = [0.0]
    view.time = type("Clock", (), {"time": staticmethod(lambda: clock[0])})
    random.seed(1)
    log = json.loads((OUT / f"{song['id']}.levels.json").read_text())
    player = Replay(log, song)
    app = App(player, Store("/nonexistent/state.json"))
    app.queue = Queue([Track(s["title"], s["id"], s["artist"], s["duration"], True) for s in SONGS], number)
    app.track, app.prompt, app.theme = app.queue.tracks[number], False, theme
    app.view, app.party = ("dancer", True) if name == "party" else (name, False)
    app.fetch_ahead = lambda: None
    app.cover = art.open_cover((OUT / f"{song['id']}.jpg").read_bytes())
    app.tint = art.tint(app.cover)
    app.lyrics = lyrics.parse((OUT / f"{song['id']}.lrc").read_text("utf-8"))
    eye = view.View(app, "kitty", (10, 20), True)
    frames, old, picture = [], None, None
    for i in range(int(song["length"] * FPS)):
        clock[0] = i / FPS
        player.at(clock[0])
        app.tick()
        new = eye.draw(*size)
        frames.append(encode(old, new))
        old, picture = new, new.picture and new.picture[1:]
    tape = {"w": size[0], "h": size[1], "fps": FPS, "picture": picture, "tint": app.tint, "frames": frames}
    kind = "party" if name == "party" else f"{name}-{theme}"
    (OUT / f"tape-{label}-{song['id']}-{kind}.json").write_text(json.dumps(tape, ensure_ascii=False, separators=(",", ":")), "utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--measure", action="store_true")
    if parser.parse_args().measure:
        for song in SONGS:
            measure(song["id"])
    # The app frames a cover as a square, so the page gets the same picture.
    for song in SONGS:
        art.open_cover((OUT / f"{song['id']}.jpg").read_bytes()).save(OUT / f"tape-{song['id']}.jpg", quality=90)
    views = [("party", "ember")] + [(v, t) for v in ("album", "dancer", "lyrics") for t in themes.NAMES]
    with ProcessPoolExecutor() as pool:
        jobs = [pool.submit(record, n, v, t, label) for n in range(len(SONGS)) for v, t in views for label in SIZES]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()

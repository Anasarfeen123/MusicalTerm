"""Real sound through the real mpv, sent nowhere. Skipped where mpv isn't installed."""

import math
import shutil
import struct
import time
import wave

import pytest

from musicalterm.mpv import Mpv

pytestmark = pytest.mark.skipif(not shutil.which("mpv"), reason="mpv isn't installed")


def tone(path, seconds, rate=44100, channels=1):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i * 0.06))) * channels for i in range(int(rate * seconds))))
    return str(path)


@pytest.mark.parametrize("even", [True, False])
def test_songs_play_to_their_end_and_run_into_each_other(tmp_path, even):
    events, start = [], time.time()
    log = tmp_path / "log"
    player = Mpv(lambda name, data: events.append((name, time.time() - start)), extra=["--ao=null", f"--log-file={log}"])
    player.even = even
    player.start()
    try:
        player.load(tone(tmp_path / "a.wav", 4))
        player.line_up(tone(tmp_path / "b.wav", 2, 48000, 2))
        levels = []
        while [e[0] for e in events].count("ended") < 2 and time.time() - start < 20:
            player.ask_levels()
            time.sleep(0.1)
            levels.append(player.levels)
        names = [e[0] for e in events if e[0] != "pause"]
        assert names == ["loaded", "ended", "loaded", "ended"]
        when = [e[1] for e in events if e[0] != "pause"]
        assert when[1] - when[0] > 3.2, "the first song was cut short"
        assert when[2] - when[1] < 0.3, "there was a gap"
        assert player.metering and player.even == even and any(l and max(l) > 0.2 for l in levels)
        assert log.read_text(errors="replace").count("AO: [null]") == 1, "the sound device was reopened"
    finally:
        player.close()

"""The connection to mpv, against a stand-in program that speaks the same language."""

import os
import queue
import sys

import pytest

from musicalterm.mpv import Mpv, PlayerError

FAKE = f"""#!{sys.executable}
import json, socket, sys
path = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--input-ipc-server"))
server = socket.socket(socket.AF_UNIX); server.bind(path); server.listen()
c, _ = server.accept()
def send(*messages): c.sendall(b"".join(json.dumps(m).encode() + b"\\n" for m in messages))
for line in c.makefile("rb"):
    m = json.loads(line); name = m["command"][0]
    if name == "quit": break
    if name == "loadfile":
        # An answer between events, in one piece, is what broke the first version.
        send({{"event": "file-loaded"}}, {{"error": "success", "request_id": 0}}, {{"event": "property-change", "name": "time-pos", "data": 1.5}},
             {{"event": "end-file", "reason": "eof" if m["command"][1] == "good" else "error", "file_error": "no"}})
    elif name == "stop": send({{"event": "end-file", "reason": "stop"}})
    elif name == "crash": sys.exit(3)
    elif name == "get_property": send({{"request_id": 1, "error": "success", "data": {{f"lavfi.astats.{{i}}.RMS_level": "-20" if i < 8 else "-inf" for i in range(1, 9)}}}})
"""


@pytest.fixture
def player(tmp_path, monkeypatch):
    exe = tmp_path / "mpv"
    exe.write_text(FAKE)
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    events = queue.Queue()
    p = Mpv(lambda *e: events.put(e))
    p.events = events
    p.start()
    yield p
    p.close()


def names(player, n):
    return [player.events.get(timeout=5)[0] for _ in range(n)]


def test_songs_that_play_and_songs_that_do_not(player):
    player.load("good")
    assert names(player, 2) == ["loaded", "ended"] and player.props["time-pos"] == 1.5
    player.load("bad")
    assert names(player, 2) == ["loaded", "failed"]


def test_a_crash_is_noticed_but_quitting_is_not(player):
    player.send("crash")
    assert names(player, 1) == ["gone"]


def test_closing_leaves_nothing_behind(player):
    folder = player.dir
    assert os.stat(folder).st_mode & 0o077 == 0
    player.close()
    assert not os.path.exists(folder) and not player.alive() and player.events.empty()


def test_levels(player):
    player.ask_levels()
    player.load("good")
    names(player, 2)
    assert len(player.levels) == 6 and all(0 <= v <= 1 for v in player.levels)


def test_missing_mpv(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(PlayerError, match="isn't installed"):
        Mpv(print).start()

import json
import time

from conftest import FakePlayer, tracks

from musicalterm.app import App, Queue
from musicalterm.sources import Stream
from musicalterm.store import Store


def loaded(app):
    return [c[1] for c in app.player.calls if c[0] == "load"]


def test_looking_at_the_next_song_never_changes_it():
    q = Queue(tracks(10), 0, shuffle=True)
    assert len({q.peek() for _ in range(50)}) == 1


def test_shuffle_plays_every_song_once():
    q = Queue(tracks(10), 0, shuffle=True)
    seen = [0]
    for _ in range(9):
        q.go(q.peek())
        seen.append(q.current)
    assert sorted(seen) == list(range(10))
    assert q.peek("off") is None


def test_order_and_repeat():
    q = Queue(tracks(3), 2)
    assert q.peek("all") == 0 and q.peek("off") is None
    q.go(0)
    assert q.previous() == 2


def test_a_playlist_starts_and_moves_on(app):
    app.open("a playlist")
    assert loaded(app) == ["sound:u0"] and not app.prompt
    app.on_mpv(("loaded", None))
    app.on_mpv(("ended", None))
    app.next()
    assert loaded(app) == ["sound:u0", "sound:u1", "sound:u2"]


def test_a_search_waits_for_a_choice(app):
    app.open("search")
    assert app.panel == "queue" and loaded(app) == []
    app.key("down")
    app.key("enter")
    assert loaded(app) == ["sound:u1"]


def test_nothing_found_goes_back_to_the_prompt(app):
    app.open("nothing")
    assert app.prompt and app.prompt_error == "No songs found"


def test_a_broken_song_is_skipped(app):
    app.sources.broken = {"u0"}
    app.open("a playlist")
    assert loaded(app) == ["sound:u1"] and "private" in app.message


def test_it_stops_and_says_why_when_nothing_plays(app):
    app.sources.broken = {"u0", "u1", "u2"}
    app.open("a playlist")
    assert app.track is None and "private" in app.trouble


def test_an_old_address_is_replaced_once(app):
    app.open("a playlist")
    app.on_mpv(("failed", "loading failed"))
    assert app.sources.looked_up == ["u0", "u0"] and app.queue.current == 0
    app.on_mpv(("failed", "loading failed"))
    assert app.queue.current == 1


def test_a_too_early_address_is_tried_again(app):
    app.queue = Queue(tracks(1), 0)
    app.sources.resolve = lambda t: Stream("sound", ready_at=time.time() - 1)
    app.play(0)
    app.start_sound = lambda *a: app.player.calls.append(("again",))
    app.on_mpv(("failed", None))
    assert ("again",) in app.player.calls


def test_any_letter_can_be_typed_in_the_filter(app):
    app.open("a playlist")
    for ch in "/vzeq?":
        app.key(ch)
    assert app.filter == "vzeq?" and not app.done and not app.help and not app.party


def test_quit_keys(app):
    app.open("a playlist")
    app.key("q")
    assert app.done


def test_volume_stays_in_range_and_unmutes(app):
    app.open("a playlist")
    app.key("m")
    for _ in range(30):
        app.key("up")
    assert app.volume == 100 and not app.muted


def test_everything_is_remembered(app, tmp_path):
    app.open("a playlist")
    app.key("n")
    app.key("f")
    app.key("t")
    app.set_volume(35)
    app.save()
    again = App(FakePlayer(), Store(tmp_path / "state.json"), app.sources, app.words)
    assert again.volume == 35 and again.theme == "neon" and list(again.favourites) == ["u1"]
    assert [t.title for t in again.saved] == ["Song 0", "Song 1", "Song 2"] and again.recent == ["a playlist"]
    again.work = app.work
    label, carry_on = again.offers()[0]
    assert "Song 1" in label
    carry_on()
    assert again.track.url == "u1"


def test_damaged_settings_are_ignored(tmp_path):
    path = tmp_path / "state.json"
    for text in ("{oops", "[1]", json.dumps({"volume": "loud", "theme": 3, "queue": [1, {"title": "x"}], "recent": [None]})):
        path.write_text(text)
        app = App(FakePlayer(), Store(path))
        assert app.volume == 70 and app.theme == "ember" and app.saved == [] and app.recent == []


def test_a_new_song_ignores_the_old_ones_late_answer(app):
    app.queue = Queue(tracks(2))
    late = []
    app.work = lambda job, then: late.append((job, then))
    app.play(0)
    app.play(1)
    late[0][1](late[0][0](), None)
    assert loaded(app) == []
    late[1][1](late[1][0](), None)
    assert loaded(app) == ["sound:u1"]

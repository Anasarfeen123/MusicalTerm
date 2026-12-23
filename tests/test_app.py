import json
import random
import time

import pytest
from conftest import FakePlayer, tracks

from musicalterm.app import App, Queue
from musicalterm.sources import Stream, Track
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
    offer = again.offers()[0]
    assert "Song 1" in offer[0]
    again.take(offer)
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


# ── Changing the queue ───────────────────────────────────────────────────────

def titles(queue):
    return [t.title[-1] for t in queue.tracks]


def order(queue):
    """Every song still to come, in the order it will play."""
    q = Queue(queue.tracks, queue.current)
    q.shuffle, q.upcoming = queue.shuffle, list(queue.upcoming)
    out = []
    while (after := q.peek("off")) is not None:
        q.go(after)
        out.append(q.tracks[after].title[-1])
    return out


@pytest.mark.parametrize("shuffle", [False, True])
def test_any_change_keeps_the_playing_song_and_loses_nothing(shuffle):
    rng = random.Random(5)
    for _ in range(300):
        q = Queue(tracks(6), rng.randrange(6), shuffle)
        for _ in range(rng.randrange(3)):
            q.go(q.peek())
        playing, before = q.tracks[q.current], order(q)
        at, to = rng.randrange(6), rng.randrange(6)
        what = rng.choice(["move", "soon", "remove", "insert"])
        if what == "move":
            q.move(at, to)
        elif what == "soon" and at != q.current:
            title = q.tracks[at].title[-1]
            q.soon(at)
            assert order(q)[0] == title
        elif what == "remove" and at != q.current:
            gone = q.remove(at).title[-1]
            assert order(q) == [x for x in before if x != gone]
        elif what == "insert":
            q.insert(at, [Track("Song X", "x")], soon=shuffle)
            assert "X" in order(q) or at <= q.current
        assert q.tracks[q.current] is playing
        assert all(0 <= i < len(q.tracks) for i in q.upcoming + q.history)
        if shuffle:
            assert q.current not in q.upcoming and len(set(q.upcoming)) == len(q.upcoming)


def test_removing_songs_and_undo(app):
    app.open("a playlist")
    app.key("tab")
    app.key("down")
    app.key("x")
    assert titles(app.queue) == ["0", "2"] and app.track.title == "Song 0"
    app.key("u")
    assert titles(app.queue) == ["0", "1", "2"]


def test_removing_the_playing_song_plays_the_next(app):
    app.open("a playlist")
    app.key("tab")
    app.key("x")
    assert app.track.title == "Song 1" and app.queue.tracks[app.queue.current] is app.track
    app.key("x")
    app.key("x")
    assert app.track is None and app.queue.tracks == [] and app.player.calls[-1][0] == "stop"
    app.save()
    assert app.store.tracks("queue") == []


def test_removing_the_last_song_in_the_list_while_it_plays(app):
    app.open("a playlist")
    app.play(2)
    app.key("tab")
    app.key("x")
    assert app.track.title == "Song 0"


def test_moving_songs(app):
    app.open("a playlist")
    app.key("tab")
    app.key("shift-down")
    assert titles(app.queue) == ["1", "0", "2"] and app.queue.current == 1 and app.cursor == 1
    app.key("[")
    app.key("[")
    assert titles(app.queue) == ["0", "1", "2"]


def test_play_next(app):
    app.open("a playlist")
    app.key("tab")
    app.key("end")
    app.key("y")
    assert titles(app.queue) == ["0", "2", "1"]


def test_searching_keeps_the_queue(app):
    app.open("a playlist")
    app.open("search")
    assert app.results and len(app.queue.tracks) == 3
    app.key("down")
    app.key("y")
    assert app.results and [t.title for t in app.queue.tracks] == ["Song 0", "Song 1", "Song 1", "Song 2"]
    app.key("x")
    app.key("enter")
    assert app.results is None and len(app.queue.tracks) == 5 and app.queue.current == 1 and app.panel == "player"
    app.open("search")
    app.key("esc")
    assert app.results is None and app.cursor == 1 and app.track is app.queue.tracks[1]


def test_adding_to_the_queue(app):
    app.open("a playlist")
    app.key("o")
    for ch in "more":
        app.key(ch)
    app.key("tab")
    assert len(app.queue.tracks) == 6 and app.queue.current == 0 and not app.prompt


# ── Playlists ────────────────────────────────────────────────────────────────

def test_playlists(app, tmp_path):
    app.open("a playlist")
    app.key("w")
    for ch in "Rainy  day":
        app.key(ch)
    app.key("enter")
    app.key("x")
    again = App(FakePlayer(), Store(tmp_path / "state.json"), app.sources, app.words)
    again.work = app.work
    for ch in "rai":
        again.key(ch)
    again.key("down")
    again.key("enter")
    assert len(again.queue.tracks) == 3 and again.track.title == "Song 0"
    again.key("o")
    again.choice = next(i for i, o in enumerate(again.offers()) if o[3] == "Rainy day")
    again.key("delete")
    assert "Rainy day" in again.playlists
    again.key("delete")
    assert again.playlists == {} and Store(tmp_path / "state.json").get("playlists", {}) == {}


def test_damaged_playlists_are_ignored(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"playlists": {"a": 3, "b": [{"title": "x"}], "c": [{"title": "x", "url": "y"}]}}))
    assert list(App(FakePlayer(), Store(path)).playlists) == ["c"]


# ── No gap between songs ─────────────────────────────────────────────────────

def near_the_end(app):
    app.open("a playlist")
    app.on_mpv(("loaded", None))
    app.streams["u1"] = (Stream("sound:u1"), time.time())
    app.streams["u2"] = (Stream("sound:u2"), time.time())
    app.player.props = {"time-pos": 90, "duration": 100}
    app.line_up()


def test_the_next_song_is_lined_up_and_taken_over(app):
    near_the_end(app)
    assert ("line_up", "sound:u1", {}) in app.player.calls
    app.player.calls.clear()
    app.on_mpv(("ended", None))
    app.on_mpv(("loaded", None))
    assert app.track.title == "Song 1" and not app.loading
    assert not any(c[0] in ("load", "stop") for c in app.player.calls)


def test_a_change_of_plan_replaces_the_lined_up_song(app):
    near_the_end(app)
    app.key("tab")
    app.key("end")
    app.key("y")
    app.line_up()
    app.line_up()
    assert [c[:2] for c in app.player.calls if "line" in c[0]] == [("line_up", "sound:u1"), ("unline",), ("line_up", "sound:u2")]
    app.on_mpv(("ended", None))
    assert app.track.title == "Song 2"


def test_repeating_one_song_has_no_gap_either(app):
    near_the_end(app)
    app.loop = "one"
    app.streams["u0"] = (Stream("sound:u0"), time.time())
    app.line_up()
    app.line_up()
    assert app.player.calls[-1][:2] == ("line_up", "sound:u0")
    app.on_mpv(("ended", None))
    assert app.track.title == "Song 0" and app.queue.history == []


def test_the_end_of_a_song_is_not_cut_off(app):
    app.open("a playlist")
    app.on_mpv(("loaded", None))
    app.player.calls.clear()
    app.on_mpv(("ended", None))
    assert app.track.title == "Song 1" and ("stop",) not in app.player.calls
    app.key("n")
    assert ("stop",) in app.player.calls


def test_party_opens_its_stage_and_goes_back(app):
    app.open("a playlist")
    app.view = "lyrics"
    app.key("z")
    assert app.party and app.view == "dancer"
    app.key("z")
    assert not app.party and app.view == "lyrics"


def test_radio_adds_similar_songs_before_the_queue_ends(app):
    app.open("a playlist")
    app.on_mpv(("loaded", None))
    app.key("r")
    app.tune()
    assert len(app.queue.tracks) == 3  # two songs are still to come
    app.next()
    app.tune()
    urls = [t.url for t in app.queue.tracks]
    assert len(urls) == 13 and len(set(urls)) == 13 and "again" not in urls and urls[3] == "u1-0"
    app.tune()
    assert len(app.queue.tracks) == 13


def test_radio_waits_after_a_failure_and_with_repeat_one(app):
    app.open("a playlist")
    app.play(2)
    app.radio = True
    app.sources.broken.add("u2")
    app.tune()
    assert "No similar songs" in app.message and app.rest > time.time()
    app.sources.broken.clear()
    app.tune()
    assert len(app.queue.tracks) == 3
    app.loop, app.rest = "one", 0
    app.tune()
    assert len(app.queue.tracks) == 3
    app.radio = False
    app.key("r")
    assert app.loop == "all"
    app.queue.set_shuffle(True)
    app.queue.upcoming = []
    app.tune()
    assert len(app.queue.tracks) == 13 and len(app.queue.upcoming) == 10


def test_lyrics_can_be_moved_and_the_song_remembers(app):
    app.open("a playlist")
    app.key(".")
    assert app.timing == {} and "no timed lyrics" in app.message
    app.lyrics = [(1, "a"), (5, "b")]
    app.player.props = {"time-pos": 10}
    app.key(".")
    app.key(".")
    assert app.sung() == 10.5 and "0.5 s sooner" in app.message
    app.save()
    assert App(app.player, Store(app.store.path)).timing == {"u0": 0.5}
    for _ in range(3):
        app.key(",")
    assert app.sung() == 9.75 and "0.25 s later" in app.message
    app.key(".")
    assert app.timing == {}

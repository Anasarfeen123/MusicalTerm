import pytest

from musicalterm.app import App
from musicalterm.sources import Found, SourceError, Stream, Track
from musicalterm.store import Store


class FakePlayer:
    def __init__(self):
        self.calls, self.props, self.levels, self.metering = [], {}, None, True

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))


class FakeSources:
    SourceError = SourceError

    def __init__(self):
        self.broken, self.looked_up = set(), []

    def find(self, text):
        if text == "nothing":
            raise SourceError("No songs found")
        return Found(text, "search" if text == "search" else "playlist", tracks(3))

    def resolve(self, track):
        self.looked_up.append(track.url)
        if track.url in self.broken:
            raise SourceError("This video is private.")
        return Stream("sound:" + track.url, duration=100)

    def similar(self, track):
        if track.url in self.broken:
            raise SourceError("No similar songs found.")
        return [track, Track(f"{track.artist} - {track.title} (Live 1999)", "again")] + [Track(f"Tune {chr(97 + i)}", f"{track.url}-{i}") for i in range(14)]

    def cover_bytes(self, track, stream=None):
        return None


class NoLyrics:
    @staticmethod
    def find(track, duration=None):
        return []


def tracks(n):
    return [Track(f"Song {i}", f"u{i}", "Singer", 100) for i in range(n)]


@pytest.fixture
def app(tmp_path):
    a = App(FakePlayer(), Store(tmp_path / "state.json"), FakeSources(), NoLyrics)
    a.work = lambda job, then: _now(job, then)
    return a


def _now(job, then):
    try:
        then(job(), None)
    except SourceError as error:
        then(None, error)

import wave

import pytest

from musicalterm import lyrics, sources
from musicalterm.sources import SourceError, Track


def sound(path, seconds=1):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * 8000 * seconds)


def test_a_folder_in_natural_order(tmp_path):
    for name in ("10 last.wav", "2 second.wav", "1_first.wav"):
        sound(tmp_path / name)
    (tmp_path / "notes.txt").write_text("not music")
    found = sources.find(str(tmp_path))
    assert found.kind == "folder" and [t.title for t in found.tracks] == ["1 first", "2 second", "10 last"]
    assert found.tracks[0].duration == pytest.approx(1)
    assert sources.resolve(found.tracks[0]).url.endswith("1_first.wav")


def test_problems_are_explained(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    for text in (str(tmp_path), str(tmp_path / "a.txt"), str(tmp_path / "missing"), "~/surely/not/here"):
        with pytest.raises(SourceError):
            sources.find(text)
    with pytest.raises(SourceError, match="moved or deleted"):
        sources.resolve(Track("x", str(tmp_path / "gone.mp3"), local=True))
    (tmp_path / "bad.mp3").write_bytes(b"junk")
    assert sources.find(str(tmp_path / "bad.mp3")).tracks[0].title == "bad"


def test_a_search_is_not_mistaken_for_a_folder(tmp_path, monkeypatch):
    (tmp_path / "queen").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "_youtube", lambda text: "searched " + text)
    assert sources.find("queen") == "searched queen"
    with pytest.raises(SourceError):
        sources.find("queen/")


@pytest.mark.parametrize("text,said", [
    ("ERROR: [youtube] x: Private video. Sign in", "private"), ("Failed to resolve 'www.youtube.com'", "internet"),
    ("Sign in to confirm you’re not a bot", "limiting"), ("Sign in to confirm your age", "age"), ("Unsupported URL: x", "link"), ("??", "--update")])
def test_youtube_errors_in_plain_words(text, said):
    assert said in sources._explain(text)


def test_links():
    assert all(map(sources.is_link, ("https://youtu.be/x", "youtube.com/watch?v=x", "music.youtube.com/x")))
    assert not any(map(sources.is_link, ("queen", "youtube hits", "/music")))


def test_cover_next_to_the_song(tmp_path):
    sound(tmp_path / "a.wav")
    (tmp_path / "Cover.jpg").write_bytes(b"jpg")
    assert sources.cover_bytes(Track("a", str(tmp_path / "a.wav"), local=True)) == b"jpg"


def test_lyric_formats():
    assert lyrics.parse("[ti:x]\n[00:12.50]one\n[00:20.00][01:00.00]two") == [(12.5, "one"), (20, "two"), (60, "two")]
    vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\n<c>hello</c>\nthere\n\n00:00:03.500 --> 00:00:04.000\nbye"
    assert lyrics.parse(vtt) == [(1, "hello there"), (3.5, "bye")]
    assert lyrics.parse("just\n\nwords") == [(None, "just"), (None, "words")]
    lines = lyrics.parse("[00:01.00]a\n[00:05.00]b")
    assert [lyrics.current(lines, t) for t in (0, 1, 4, 5)] == [-1, 0, 0, 1]


def test_song_names_from_video_titles():
    assert lyrics.guess("Queen – Bohemian Rhapsody (Official Video Remastered)", "Queen Official") == ("Bohemian Rhapsody", "Queen")
    assert lyrics.guess("Hello (Live)", "AdeleVEVO") == ("Hello (Live)", "Adele")


def test_how_much_of_a_line_is_sung():
    lines = [(0, "a line of words"), (4, ""), (10, "end"), (60, "x")]
    assert lyrics.progress(lines, -1, 0) == 0
    assert 0.4 < lyrics.progress(lines, 0, 1.6) < 0.6 and lyrics.progress(lines, 0, 3.9) == 1
    assert 0.4 < lyrics.progress(lines, 1, 6.7) < 0.6
    assert lyrics.progress(lines, 2, 20) == 1  # a long break after it doesn't slow the line down
    assert lyrics.progress([(5, "a"), (5, "b")], 0, 5) == 1


def test_lyrics_of_another_version_lose_their_timing():
    results = [{"duration": 300, "syncedLyrics": "[00:01.00]x", "plainLyrics": "x"}]
    assert lyrics._best(results, 200) == "x" and lyrics._best(results, 301) == "[00:01.00]x" and lyrics._best([], 1) is None


def test_lyrics_beside_the_file(tmp_path):
    (tmp_path / "a.lrc").write_text("[00:01.00]line")
    assert lyrics.find(Track("a", str(tmp_path / "a.mp3"), local=True)) == [(1, "line")]

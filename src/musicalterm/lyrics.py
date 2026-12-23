"""Finds lyrics and reads the formats they come in. A line is (time in seconds or None, text)."""

import json
import os
import re
from bisect import bisect_right
from urllib.parse import urlencode

from . import __version__
from .screen import clean

LEAD = 0.35  # show a line slightly before it's sung

_STAMP = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")
_CUE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s+-->")


def parse(raw):
    if not raw:
        return []
    lines = []
    for row in raw.splitlines():
        stamps = _STAMP.findall(row)
        if stamps:
            text = clean(re.sub(r"<\d+:[\d.]+>", "", _STAMP.sub("", row)))
            lines += [(int(m) * 60 + float(s.replace(":", ".")), text) for m, s in stamps]
    if lines:
        return sorted(lines)

    if "-->" in raw:
        when, words = None, []

        def finish():
            text = clean(re.sub(r"<[^>]+>|\{[^}]+\}", "", " ".join(words)))
            if when is not None and text and (not lines or lines[-1][1] != text):
                lines.append((when, text))
        for row in raw.splitlines() + [""]:
            cue = _CUE.search(row)
            if cue:
                finish()
                h, m, s, ms = cue.groups()
                when, words = int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000, []
            elif when is not None:
                if row.strip():
                    words.append(row)
                else:
                    finish()
                    when, words = None, []
        return lines
    return [(None, clean(row)) for row in raw.splitlines() if row.strip() and not re.match(r"\[\w+:.*\]$", row.strip())]


def current(lines, position):
    """Index of the line being sung, or -1 before the first."""
    if not lines or lines[0][0] is None:
        return -1
    return bisect_right([t for t, _ in lines], position + LEAD) - 1


def progress(lines, i, position):
    """How much of line `i` has been sung, 0 to 1. Only the start of a line is known, so its end is a guess from its length."""
    if i < 0:
        return 0.0
    start, text = lines[i]
    after = lines[i + 1][0] if i + 1 < len(lines) else start + 6
    length = after - start
    if text:
        length = min(length * 0.92, 1.5 + len(text) * 0.16)
    return max(0.0, min(1.0, (position + LEAD - start) / length)) if length > 0 else 1.0


_NOISE = re.compile(r"\s*[\(\[][^)\]]*\b(official|lyrics?|audio|video|visuali[sz]er|remaster(ed)?|hd|hq|4k|mv|m/v|explicit)\b[^)\]]*[\)\]]", re.I)


def guess(title, artist):
    """The song and singer behind a video title such as "Band - Song (Official Video)"."""
    title = _NOISE.sub("", title or "")
    title = re.sub(r"\s*[|｜].*$", "", title)
    parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    if len(parts) == 2:
        artist, title = parts
    title = re.sub(r"\s+(ft|feat)\.? .*$", "", title, flags=re.I)
    return clean(title).strip("\"“”'"), clean(re.sub(r"(VEVO|\s+Official)$", "", artist or ""))


def _best(results, duration):
    good = [r for r in results if isinstance(r, dict) and (r.get("syncedLyrics") or r.get("plainLyrics"))]
    if duration:
        good = [r for r in good if abs((r.get("duration") or 0) - duration) < 15] or [
            {"plainLyrics": r["plainLyrics"]} for r in good if r.get("plainLyrics")]  # another version: its timing won't match
    good.sort(key=lambda r: (not r.get("syncedLyrics"), abs((r.get("duration") or 0) - (duration or 0))))
    return (good[0].get("syncedLyrics") or good[0].get("plainLyrics")) if good else None


def find(track, duration=None):
    if track.local:
        base = os.path.splitext(track.url)[0]
        for ext in (".lrc", ".srt", ".vtt", ".txt"):
            if os.path.exists(base + ext):
                with open(base + ext, encoding="utf-8", errors="replace") as f:
                    return parse(f.read())
    from .sources import fetch
    title, artist = guess(track.title, track.artist)
    if not title or (track.local and not artist):
        return []
    query = {"track_name": title, **({"artist_name": artist} if artist else {})}
    for params in (query, {"q": f"{artist} {title}".strip()}):
        try:
            data = fetch("https://lrclib.net/api/search?" + urlencode(params), headers={"User-Agent": f"MusicalTerm/{__version__}"})
            text = _best(json.loads(data), duration or track.duration)
        except (OSError, ValueError):
            return []
        if text:
            return parse(text)
    return []

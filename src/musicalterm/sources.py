"""Finds songs: YouTube searches and links through yt-dlp, and music files on this computer."""

import os
import re
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .screen import clean

AUDIO = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".oga", ".opus", ".wma", ".aiff", ".webm", ".mka"}


class SourceError(Exception):
    """Something went wrong, said in a way the listener can act on."""


@dataclass
class Track:
    title: str
    url: str
    artist: str = ""
    duration: float | None = None
    local: bool = False

    def save(self):
        return asdict(self)

    @classmethod
    def restore(cls, data):
        try:
            return cls(clean(data["title"]), str(data["url"]), clean(data.get("artist")), data.get("duration"), bool(data.get("local")))
        except (KeyError, TypeError, AttributeError):
            return None


@dataclass
class Found:
    title: str
    kind: str  # "search", "playlist", "song" or "folder"
    tracks: list = field(default_factory=list)


@dataclass
class Stream:
    url: str
    headers: dict = field(default_factory=dict)
    duration: float | None = None
    artist: str = ""
    title: str = ""
    cover: str | None = None
    ready_at: float = 0  # YouTube refuses the address before this time


def is_link(text):
    return bool(re.match(r"(https?://|(www\.|m\.|music\.)?youtube\.com/|youtu\.be/)", text.strip(), re.I))


def _explain(error):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    low = text.lower()
    if any(s in low for s in ("name resolution", "getaddrinfo", "network is unreachable", "failed to resolve", "name or service not known")):
        return "Can't reach the internet. Check your connection and try again."
    if "sign in to confirm your age" in low:
        return "This one is age-restricted, so it can't be played here."
    if "sign in to confirm" in low or "429" in low:
        return "YouTube is limiting requests right now. Wait a few minutes and try again."
    if "private video" in low:
        return "This video is private."
    if "not available" in low or "unavailable" in low or "been removed" in low:
        return "This isn't available any more, or not in your country."
    if "unsupported url" in low:
        return "That link isn't one MusicalTerm can play."
    return "Couldn't load that. If it keeps happening, run: musicalterm --update"


def _ydl(**options):
    import yt_dlp

    class Quiet:
        def debug(self, _): pass
        info = warning = error = debug

    return yt_dlp.YoutubeDL({
        "quiet": True, "no_warnings": True, "noprogress": True, "logger": Quiet(), "socket_timeout": 15, "skip_download": True,
        "js_runtimes": {"deno": {}, "node": {}, "bun": {}}, **options})


def _extract(url, **options):
    import yt_dlp
    try:
        with _ydl(**options) as ydl:
            return ydl.extract_info(url, download=False)
    except yt_dlp.utils.YoutubeDLError as error:
        raise SourceError(_explain(error)) from error
    except OSError as error:
        raise SourceError(_explain(error)) from error


def _artist(info):
    name = info.get("artist") or info.get("uploader") or info.get("channel") or ""
    return clean(re.sub(r"\s*-\s*Topic$", "", name))


def _youtube(text):
    link = is_link(text)
    if link and not text.lower().startswith("http"):
        text = "https://" + text
    # A song opened from inside a playlist should play that song, not hundreds of others; an endless "mix" too.
    single = link and "watch?" in text and ("list=RD" in text or "list=" not in text)
    info = _extract(text if link else f"ytsearch20:{text}", extract_flat="in_playlist", noplaylist=single, playlistend=500)
    if not info:
        raise SourceError("Nothing found.")
    if "entries" not in info:
        return Found(clean(info.get("title")), "song", [Track(clean(info.get("title")) or "Untitled", info.get("webpage_url") or text, _artist(info), info.get("duration"))])
    tracks = []
    for e in info["entries"] or []:
        url = e and (e.get("webpage_url") or e.get("url"))
        if not url or e.get("title") in ("[Private video]", "[Deleted video]") or e.get("live_status") == "is_upcoming":
            continue
        if e.get("_type") == "url" and e.get("ie_key") not in (None, "Youtube") and not link:
            continue  # a channel or playlist among search results
        tracks.append(Track(clean(e.get("title")) or "Untitled", url, _artist(e), e.get("duration")))
    if not tracks:
        raise SourceError("That playlist is empty or private." if link else f"No songs found for “{text}”.")
    return Found(clean(info.get("title")) if link else text, "playlist" if link else "search", tracks)


def similar(track):
    """Songs that go with this one, from the mix YouTube makes for it. A file on this computer is looked up by its name first."""
    def video(url):
        return re.search(r"(?:[?&]v=|youtu\.be/|/shorts/)([\w-]{11})", url)
    match = None if track.local else video(track.url)
    if not match:
        match = next(filter(None, (video(t.url) for t in _youtube(f"{track.artist} {track.title}".strip()).tracks)), None)
    if not match:
        raise SourceError("No similar songs found.")
    info = _extract(f"https://www.youtube.com/watch?v={match[1]}&list=RD{match[1]}", extract_flat="in_playlist", noplaylist=False, playlistend=40)
    return [Track(clean(e.get("title")) or "Untitled", e["url"], _artist(e), e.get("duration")) for e in (info or {}).get("entries") or []
            if e and e.get("url") and 45 < (e.get("duration") or 0) < 15 * 60]  # no jingles, no hour-long compilations


def read_tags(path):
    """Title, artist, length and cover picture stored in a music file."""
    try:
        import mutagen
        easy, full = mutagen.File(path, easy=True), mutagen.File(path)
    except Exception:  # a damaged file still deserves a place in the list
        return {}
    if easy is None:
        return {}
    tags = easy.tags or {}

    def first(name):
        try:
            return clean((tags.get(name) or [""])[0])
        except (TypeError, ValueError, KeyError):
            return ""
    out = {"title": first("title"), "artist": first("artist"), "duration": getattr(easy.info, "length", None)}
    try:
        if getattr(full, "pictures", None):
            out["cover"] = full.pictures[0].data
        elif full.tags is not None:
            for key in full.tags.keys():
                if key.startswith("APIC"):
                    out["cover"] = full.tags[key].data
                    break
                if key == "covr":
                    out["cover"] = bytes(full.tags[key][0])
                    break
                if key.lower() == "metadata_block_picture":
                    import base64
                    from mutagen.flac import Picture
                    out["cover"] = Picture(base64.b64decode(full.tags[key][0])).data
                    break
    except Exception:
        pass
    return out


def _file_track(path):
    tags = read_tags(path)
    return Track(tags.get("title") or clean(path.stem.replace("_", " ")), str(path), tags.get("artist") or "", tags.get("duration"), True)


def _natural(path):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", str(path))]


def _local(path):
    path = path.resolve()
    if path.is_file():
        if path.suffix.lower() not in AUDIO:
            raise SourceError(f"{path.name} isn't a music file.")
        track = _file_track(path)
        return Found(track.title, "song", [track])
    files = sorted((p for p in path.rglob("*") if p.suffix.lower() in AUDIO and p.is_file() and not p.name.startswith(".")), key=_natural)
    if not files:
        raise SourceError(f"No music files in {path.name or path}.")
    return Found(path.name or str(path), "folder", [_file_track(p) for p in files[:5000]])


def find(text):
    """Songs for a link, a file or folder, or a search."""
    text = text.strip()
    if text.startswith("file://"):
        from urllib.parse import unquote, urlparse
        text = unquote(urlparse(text).path)
    if not is_link(text):
        path = Path(os.path.expanduser(text))
        looks_like_path = text.startswith(("/", "~", "./", "../"))
        try:
            exists = path.exists()
        except OSError:
            exists = False
        # "queen" is a search even if a folder has that name; "./queen" or "queen/" is the folder.
        if exists and (looks_like_path or path.is_file() or text.endswith("/") or text == "."):
            return _local(path)
        if looks_like_path:
            raise SourceError(f"There's nothing at {text}")
    return _youtube(text)


def resolve(track):
    """Where mpv can play a track from. YouTube addresses only last a few hours, so this runs just before playing."""
    if track.local:
        if not os.path.exists(track.url):
            raise SourceError(f"{os.path.basename(track.url)} has been moved or deleted.")
        return Stream(track.url, duration=track.duration)
    info = _extract(track.url, format="bestaudio/best", noplaylist=True)
    if not info or not info.get("url"):
        raise SourceError("There's no sound to play in that link.")
    covers = [t for t in info.get("thumbnails") or [] if t.get("url")]
    cover = max(covers, key=lambda t: (t.get("preference") or -99, t.get("width") or 0))["url"] if covers else info.get("thumbnail")
    return Stream(info["url"], info.get("http_headers") or {}, info.get("duration"), _artist(info), clean(info.get("track") or info.get("title")), cover, info.get("available_at") or 0)


def fetch(url, limit=8_000_000, headers=None):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    with urllib.request.urlopen(request, timeout=12) as response:
        return response.read(limit)


def cover_bytes(track, stream=None):
    """The album picture as image data, or None."""
    if track.local:
        data = read_tags(track.url).get("cover")
        if data:
            return data
        folder = Path(track.url).parent
        names = [Path(track.url).stem] + ["cover", "folder", "front", "album", "artwork"]
        for name in names:
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                for option in (folder / (name + ext), folder / (name.title() + ext)):
                    if option.is_file():
                        return option.read_bytes()
        return None
    if stream and stream.cover:
        return fetch(stream.cover)
    return None

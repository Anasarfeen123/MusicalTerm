"""Remembers the volume, theme, queue, favourites and recent searches between sessions."""

import json
import os
import tempfile
from pathlib import Path

from .sources import Track


def folder():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "musicalterm"


class Store:
    def __init__(self, path=None):
        self.path = Path(path) if path else folder() / "state.json"
        self.data = {}
        try:
            data = json.loads(self.path.read_text("utf-8"))
            self.data = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            pass

    def get(self, name, default):
        value = self.data.get(name, default)
        return value if type(value) is type(default) else default

    def tracks(self, name):
        return [t for t in map(Track.restore, self.get(name, [])) if t]

    def playlist(self, name):
        tracks = self.get("playlists", {}).get(name)
        return [t for t in map(Track.restore, tracks) if t] if isinstance(tracks, list) else []

    def save(self, **values):
        self.data.update(values)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle, temp = tempfile.mkstemp(dir=self.path.parent)
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(temp, self.path)
        except OSError:
            pass  # a full or read-only disk shouldn't stop the music

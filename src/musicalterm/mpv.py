"""Plays sound through mpv, controlled over its local socket."""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time

# Splits a copy of the sound into frequency bands and measures each one, so the equaliser shows the real music.
BANDS = [(20, 90), (90, 220), (220, 500), (500, 1200), (1200, 3500), (3500, 14000)]


# Brings every song to the same loudness, leaving its own quiet and loud parts. The filter works at 192 kHz and gives out the last
# three seconds in one lump, which would make mpv think the song is over; the rest of the chain undoes both.
EVEN = "@even:lavfi=[loudnorm=I=-14:TP=-1.5:LRA=20,aresample=48000,asetnsamples=n=1024:p=0]"


def _meter_filter():
    n = len(BANDS)
    parts = ["aformat=sample_fmts=fltp:channel_layouts=stereo", f"asplit={n + 1}[out]" + "".join(f"[i{i}]" for i in range(n))]
    chain = ",".join(parts)
    for i, (low, high) in enumerate(BANDS):
        chain += f";[i{i}]pan=mono|c0=0.5*c0+0.5*c1,highpass=f={low},lowpass=f={high}[b{i}]"
    chain += ";[out]" + "".join(f"[b{i}]" for i in range(n)) + f"amerge=inputs={n + 1},astats=metadata=1:reset=2"
    chain += ":measure_perchannel=RMS_level:measure_overall=none,pan=stereo|c0=c0|c1=c1"
    return f"@meter:lavfi=[{chain}]"


class PlayerError(Exception):
    pass


class Mpv:
    """One mpv process kept for the whole session. Things that happen are reported through `on_event(name, data)`."""

    WATCH = ("time-pos", "duration", "pause", "paused-for-cache")

    def __init__(self, on_event, volume=70, extra=()):
        self.on_event, self.volume, self.extra = on_event, volume, list(extra)
        self.props, self.levels = {}, None
        self.proc = self.sock = None
        self.lock = threading.Lock()
        self.dir = None
        self.closing = False
        self.metering, self.even = True, True

    def start(self):
        exe = shutil.which("mpv")
        if not exe:
            raise PlayerError("mpv isn't installed. It plays the sound, so install it first (see musicalterm --check).")
        self.dir = tempfile.mkdtemp(prefix="musicalterm-")
        path = os.path.join(self.dir, "mpv.sock")
        self.proc = subprocess.Popen(
            [exe, "--no-config", "--idle=yes", "--no-video", "--no-terminal", "--audio-display=no", "--ytdl=no", "--force-window=no",
             "--audio-client-name=MusicalTerm", "--volume-max=100", "--network-timeout=20", "--gapless-audio=yes", "--prefetch-playlist=yes", f"--volume={self.volume}",
             f"--input-ipc-server={path}", *self.extra],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        end = time.time() + 8
        while True:
            try:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.connect(path)
                break
            except OSError:
                self.sock.close()
                if time.time() > end or self.proc.poll() is not None:
                    self.close()
                    raise PlayerError("mpv didn't start. Try running mpv by itself to see why.") from None
                time.sleep(0.05)
        threading.Thread(target=self._read, daemon=True).start()
        for i, name in enumerate(self.WATCH, 1):
            self.send("observe_property", i, name)
        self.set_even(self.even)

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def send(self, *command, request=0):
        try:
            with self.lock:
                self.sock.sendall(json.dumps({"command": command, "request_id": request}).encode() + b"\n")
            return True
        except (OSError, AttributeError):
            return False

    def _read(self):
        try:
            for line in self.sock.makefile("rb"):
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                self._handle(msg)
        except (OSError, ValueError):
            pass
        if not self.closing:
            self.on_event("gone", None)

    def _handle(self, msg):
        event = msg.get("event")
        if event == "property-change":
            self.props[msg["name"]] = msg.get("data")
            if msg["name"] == "pause":
                self.on_event("pause", bool(msg.get("data")))
        elif event == "end-file":
            if msg.get("reason") in ("eof", "error"):
                self.on_event("ended" if msg["reason"] == "eof" else "failed", msg.get("file_error"))
        elif event == "file-loaded":
            self.on_event("loaded", None)
        elif msg.get("request_id") == 1:
            self.levels = self._bands(msg.get("data"))
        elif msg.get("request_id") == 2 and msg.get("error") != "success":
            if self.even:
                self.set_even(False)  # an mpv built without this filter: try again with only the meter
            else:
                self.metering = False

    @staticmethod
    def _bands(data):
        """Loudness of each band, 0 to 1."""
        if not isinstance(data, dict):
            return None
        out = []
        for i in range(len(BANDS)):
            try:
                db = float(data[f"lavfi.astats.{i + 3}.RMS_level"])
            except (KeyError, ValueError):
                return None
            db += i * 3.5  # music has far less energy in high notes; lift them so every bar moves
            out.append(0.0 if db != db else max(0.0, min(1.0, (db + 52) / 42)))
        return out

    def ask_levels(self):
        if self.metering:
            self.send("get_property", "af-metadata/meter", request=1)

    def load(self, url, headers=None):
        self.props["time-pos"] = self.props["duration"] = self.levels = None
        self.send("set_property", "http-header-fields", [f"{k}: {v}" for k, v in (headers or {}).items()])
        self.send("set_property", "pause", False)
        self.send("loadfile", url, "replace")

    def line_up(self, url, headers=None):
        """Play this straight after the current song, without a gap."""
        if headers:
            self.send("set_property", "http-header-fields", [f"{k}: {v}" for k, v in headers.items()])
        self.send("loadfile", url, "append")

    def unline(self):
        self.send("playlist-clear")  # keeps the song that is playing

    def set_even(self, on):
        self.even = on
        self.send("af", "set", ",".join(([EVEN] if on else []) + [_meter_filter()]), request=2)

    def stop(self):
        self.send("stop")

    def pause(self, on):
        self.send("set_property", "pause", bool(on))

    def seek(self, seconds, how="relative"):
        self.send("seek", seconds, how)

    def set_volume(self, value):
        self.volume = value
        self.send("set_property", "volume", value)

    def mute(self, on):
        self.send("set_property", "mute", bool(on))

    def close(self):
        self.closing = True
        self.send("quit")
        if self.proc:
            try:
                self.proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.sock:
            self.sock.close()
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)
            self.dir = None

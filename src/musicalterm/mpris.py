"""Media keys and desktop widgets on Linux, through the MPRIS standard."""

import asyncio
import threading

NAME = "org.mpris.MediaPlayer2.musicalterm"


def start(app):
    """Runs in the background. Returns a function to call when the song or state changes, or None if there's no desktop bus."""
    try:
        from dbus_fast import PropertyAccess, Variant
        from dbus_fast.aio import MessageBus
        from dbus_fast.service import ServiceInterface, dbus_property, method, signal
    except ImportError:
        return None

    class Root(ServiceInterface):
        def __init__(self):
            super().__init__("org.mpris.MediaPlayer2")

        @method()
        def Raise(self): pass

        @method()
        def Quit(self): app.post("quit")

        @dbus_property(access=PropertyAccess.READ)
        def CanQuit(self) -> "b": return True

        @dbus_property(access=PropertyAccess.READ)
        def CanRaise(self) -> "b": return False

        @dbus_property(access=PropertyAccess.READ)
        def HasTrackList(self) -> "b": return False

        @dbus_property(access=PropertyAccess.READ)
        def Identity(self) -> "s": return "MusicalTerm"

        @dbus_property(access=PropertyAccess.READ)
        def SupportedUriSchemes(self) -> "as": return []

        @dbus_property(access=PropertyAccess.READ)
        def SupportedMimeTypes(self) -> "as": return []

    class Player(ServiceInterface):
        def __init__(self):
            super().__init__("org.mpris.MediaPlayer2.Player")

        @method()
        def Next(self): app.post("next")

        @method()
        def Previous(self): app.post("previous")

        @method()
        def Pause(self): app.post("pause", True)

        @method()
        def Play(self): app.post("pause", False)

        @method()
        def PlayPause(self): app.post("toggle")

        @method()
        def Stop(self): app.post("pause", True)

        @method()
        def Seek(self, offset: "x"): app.post("seek", offset / 1e6)

        @method()
        def SetPosition(self, track: "o", position: "x"):
            if track == self.track():
                app.post("goto", position / 1e6)

        @method()
        def OpenUri(self, uri: "s"): pass

        @signal()
        def Seeked(self, position) -> "x": return position

        def track(self):
            return f"/org/musicalterm/track/{app.plays}"

        @dbus_property(access=PropertyAccess.READ)
        def PlaybackStatus(self) -> "s":
            return "Stopped" if app.track is None else "Paused" if app.paused else "Playing"

        @dbus_property(access=PropertyAccess.READ)
        def Metadata(self) -> "a{sv}":
            t = app.track
            if t is None:
                return {}
            out = {"mpris:trackid": Variant("o", self.track()), "xesam:title": Variant("s", t.title), "xesam:artist": Variant("as", [t.artist] if t.artist else [])}
            length = app.duration()
            if length:
                out["mpris:length"] = Variant("x", int(length * 1e6))
            if app.cover_url:
                out["mpris:artUrl"] = Variant("s", app.cover_url)
            return out

        @dbus_property(access=PropertyAccess.READ)
        def Position(self) -> "x": return int(app.position() * 1e6)

        @dbus_property()
        def Volume(self) -> "d": return app.volume / 100

        @Volume.setter
        def Volume(self, value: "d"): app.post("volume", round(max(0.0, min(1.0, value)) * 100))

        @dbus_property(access=PropertyAccess.READ)
        def Rate(self) -> "d": return 1.0

        @dbus_property(access=PropertyAccess.READ)
        def MinimumRate(self) -> "d": return 1.0

        @dbus_property(access=PropertyAccess.READ)
        def MaximumRate(self) -> "d": return 1.0

        @dbus_property(access=PropertyAccess.READ)
        def CanGoNext(self) -> "b": return True

        @dbus_property(access=PropertyAccess.READ)
        def CanGoPrevious(self) -> "b": return True

        @dbus_property(access=PropertyAccess.READ)
        def CanPlay(self) -> "b": return True

        @dbus_property(access=PropertyAccess.READ)
        def CanPause(self) -> "b": return True

        @dbus_property(access=PropertyAccess.READ)
        def CanSeek(self) -> "b": return True

        @dbus_property(access=PropertyAccess.READ)
        def CanControl(self) -> "b": return True

    loop, player, ready = asyncio.new_event_loop(), Player(), threading.Event()
    ok = []

    async def serve():
        try:
            bus = await asyncio.wait_for(MessageBus().connect(), 3)
            bus.export("/org/mpris/MediaPlayer2", Root())
            bus.export("/org/mpris/MediaPlayer2", player)
            await bus.request_name(NAME)
            ok.append(bus)
        except Exception:  # no desktop session, e.g. over ssh: media keys simply aren't available
            return
        finally:
            ready.set()
        await bus.wait_for_disconnect()

    def run():
        try:
            loop.run_until_complete(serve())
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()
    ready.wait(4)
    if not ok:
        return None

    def changed(seeked=None):
        def tell():
            player.emit_properties_changed({"PlaybackStatus": player.PlaybackStatus, "Metadata": player.Metadata, "Volume": player.Volume})
            if seeked is not None:
                player.Seeked(int(seeked * 1e6))
        loop.call_soon_threadsafe(tell)
    return changed

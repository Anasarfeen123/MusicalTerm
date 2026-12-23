"""The `musicalterm` command."""

import argparse
import os
import shutil
import signal
import subprocess
import sys

from . import __version__
from .themes import NAMES


def install_hint():
    if sys.platform == "darwin":
        return "brew install mpv"
    for tool, command in (("dnf", "sudo dnf install mpv"), ("apt", "sudo apt install mpv"), ("pacman", "sudo pacman -S mpv"),
                          ("zypper", "sudo zypper install mpv"), ("apk", "sudo apk add mpv"), ("brew", "brew install mpv")):
        if shutil.which(tool):
            return command
    return "see https://mpv.io/installation"


def check():
    """Report whether everything the player needs is here."""
    good = True

    def row(ok, name, note):
        print(f"  {'✓' if ok else '✕'} {name:<12} {note}")
        return ok
    print(f"MusicalTerm {__version__}")
    mpv = shutil.which("mpv")
    if mpv:
        version = subprocess.run([mpv, "--no-config", "--version"], capture_output=True, text=True).stdout.split("\n")[0].split(" Copyright")[0]
        row(True, "mpv", version)
    else:
        good = row(False, "mpv", f"missing. Install it with: {install_hint()}")
    import yt_dlp
    row(True, "yt-dlp", yt_dlp.version.__version__)
    env_bin = os.path.dirname(sys.executable)
    runtime = next((r for r in ("deno", "node", "bun") if shutil.which(r) or os.path.exists(os.path.join(env_bin, r))), None)
    row(bool(runtime), "JavaScript", runtime or "no deno, node or bun found; some YouTube songs may not play")
    colour = os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")
    row(colour, "Colours", "full colour" if colour else "COLORTERM isn't set, so album art may look rougher")
    if sys.platform == "linux":
        row("DBUS_SESSION_BUS_ADDRESS" in os.environ, "Media keys", "available" if "DBUS_SESSION_BUS_ADDRESS" in os.environ else "no desktop session")
    return 0 if good else 1


def update():
    """YouTube changes often; a newer yt-dlp is the usual cure."""
    if sys.prefix == sys.base_prefix:  # installed by the system's package manager, which has to do it
        print("MusicalTerm was installed as a system package. Update yt-dlp the same way, for example: sudo pacman -Syu", file=sys.stderr)
        return 1
    print("Updating yt-dlp…")
    command = [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp[default,deno]"]
    if subprocess.run([sys.executable, "-m", "pip", "--version"], capture_output=True).returncode:
        if not shutil.which("uv"):
            print("pip isn't available here. Reinstall MusicalTerm instead.", file=sys.stderr)
            return 1
        command = ["uv", "pip", "install", "--python", sys.executable, "--upgrade", "yt-dlp[default,deno]"]
    return subprocess.run(command).returncode


def run(app, terminal, view):
    from time import monotonic
    due = monotonic()
    while not app.done:
        app.pump()
        app.tick()
        terminal.show(view.draw(*terminal.size()))
        terminal.pointer(app.pointer())
        moving = app.party or (app.prompt and not app.queue.tracks) or app.busy or app.loading or (app.track and not app.paused)
        due = max(due + (1 / 15 if moving else 1 / 5), monotonic())
        while not app.done and (left := due - monotonic()) > 0:
            events = terminal.keys(left)
            before = app.under(*app.hover, ("click",)), app.hover[1]
            for event in events:
                app.key(event)
            terminal.pointer(app.pointer())
            # A mouse that only moves within the same thing changes nothing on screen.
            if events and (any(e[:2] != ("mouse", "move") for e in events) or before != (app.under(*app.hover, ("click",)), app.hover[1])):
                app.pump()
                break


def main(argv=None):
    parser = argparse.ArgumentParser(prog="musicalterm", description="A music player that lives in your terminal.",
                                     epilog='Examples:  musicalterm "boards of canada"   musicalterm ~/Music   musicalterm https://youtu.be/…')
    parser.add_argument("what", nargs="*", help="a search, a YouTube link, or a music file or folder")
    parser.add_argument("--playlist", metavar="NAME", help="play a playlist you saved")
    parser.add_argument("--playlists", action="store_true", help="list the playlists you saved")
    parser.add_argument("--theme", choices=NAMES, help="start with this theme")
    parser.add_argument("--check", action="store_true", help="check that everything it needs is installed")
    parser.add_argument("--update", action="store_true", help="update yt-dlp, if songs stop playing")
    parser.add_argument("--version", action="version", version=f"MusicalTerm {__version__}")
    args = parser.parse_args(argv)
    if args.check:
        return check()
    if args.update:
        return update()
    if args.playlists or args.playlist:
        from .store import Store
        saved = {name.lower(): name for name in Store().get("playlists", {})}
        if args.playlists:
            print("\n".join(sorted(saved.values(), key=str.lower)) or "No playlists yet. Press W while songs are in the queue to save one.")
            return 0
        if args.playlist.lower() not in saved:
            print(f"There's no playlist called {args.playlist}. See them with: musicalterm --playlists", file=sys.stderr)
            return 1
        args.playlist = saved[args.playlist.lower()]
    if os.name != "posix":
        print("MusicalTerm needs Linux or macOS. On Windows, use WSL.", file=sys.stderr)
        return 1
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("MusicalTerm has to run in a terminal window.", file=sys.stderr)
        return 1
    if not shutil.which("mpv"):
        print(f"MusicalTerm plays sound through mpv, which isn't installed.\nInstall it with:  {install_hint()}", file=sys.stderr)
        return 1

    from . import mpris
    from .app import App
    from .mpv import Mpv, PlayerError
    from .screen import Terminal
    from .store import Store
    from .view import View
    os.environ["PATH"] += os.pathsep + os.path.dirname(sys.executable)  # where pip puts deno, which yt-dlp uses
    app = App(None, Store())
    app.player = Mpv(lambda name, data: name != "pause" and app.post("mpv", (name, data)), app.volume)
    app.player.even = app.even
    if args.theme:
        app.theme = args.theme
    # Closing the window must stop the music and save the queue, just like quitting.
    for name in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(name, lambda *_: sys.exit(0))
    try:
        app.player.start()
        if sys.platform == "linux":
            app.changed = mpris.start(app)
        if args.playlist and app.playlists.get(args.playlist):
            app.fill(app.playlists[args.playlist], start=0)
        elif args.what:
            what = " ".join(args.what)
            app.typed = what
            app.open(what)
        with Terminal() as terminal:
            app.can_picture = bool(terminal.pictures)
            run(app, terminal, View(app, terminal.pictures, terminal.cell, terminal.big))
    except PlayerError as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    finally:
        app.save()
        app.player.close()
    return 0

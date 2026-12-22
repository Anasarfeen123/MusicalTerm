# MusicalTerm

A music player that lives in your terminal. Search YouTube or paste a link, and it plays with album art, synced lyrics and a queue, without opening a browser.

![MusicalTerm playing a song in the terminal, with album art](image.png)

## What it does

- **Plays** YouTube and YouTube Music songs, playlists and searches, as well as files on your computer.
- **Draws album art** in the terminal with coloured half-block characters.
- **Shows lyrics** in time with the music when they're available.
- **Shuffles properly:** every track plays once before any repeats.
- **Keeps a queue** you can filter, with favourites.
- **Changes theme** while the music plays.
- **Works with your desktop's media keys** through MPRIS.

## Install

You need Linux, Python 3.8 or newer, [mpv](https://mpv.io) and a terminal that supports 24-bit colour, at least 82×24 characters.

```bash
sudo dnf install mpv     # Fedora
sudo apt install mpv     # Debian and Ubuntu
sudo pacman -S mpv       # Arch
```

Then:

```bash
git clone https://github.com/Anasarfeen123/MusicalTerm.git
cd MusicalTerm
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Paste a link or type a search, and it starts playing.

If `dbus-python` or `PyGObject` won't install, add your distribution's D-Bus and GLib development packages, then try again.

## Controls

| Key | Action |
|---|---|
| <kbd>Space</kbd> or <kbd>P</kbd> | Play or pause |
| <kbd>N</kbd> / <kbd>B</kbd> | Next / previous track |
| <kbd>←</kbd> / <kbd>→</kbd> | Back / forward 10 seconds |
| <kbd>↑</kbd> / <kbd>↓</kbd> | Volume |
| <kbd>M</kbd> | Mute |
| <kbd>S</kbd> / <kbd>L</kbd> | Shuffle / repeat |
| <kbd>V</kbd> | Switch between album art, dancer and lyrics |
| <kbd>Tab</kbd> | Switch between the player and the queue |
| <kbd>/</kbd> | Filter the queue |
| <kbd>F</kbd> | Add or remove a favourite |
| <kbd>A</kbd> | Show all tracks or only favourites |
| <kbd>T</kbd> | Change theme |
| <kbd>E</kbd> | Show or hide the equaliser bars |
| <kbd>Z</kbd> | Party mode |
| <kbd>?</kbd> | Help |
| <kbd>Q</kbd> | Quit |

## How it works

`yt-dlp` finds the audio stream, `mpv` plays it in the background, and the Python interface controls `mpv` through a local socket.

| File | What it does |
|---|---|
| `main.py` | Starts the player |
| `ui.py` | The interface, controls and themes |
| `player.py` | Runs and controls `mpv` |
| `core.py` | Finds tracks, artwork and lyrics |
| `artmusic.py` | Turns images into terminal characters |

## If something stops playing

YouTube changes often, and an old `yt-dlp` is the usual cause. Update it with `pip install -U yt-dlp`.

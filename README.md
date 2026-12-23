<div align="center">

# MusicalTerm

A music player that lives in your terminal. Search for a song, paste a link or open a folder, and it plays with the album cover, lyrics in time with the music, and a dancer who follows the beat.

[![Try the demo](https://img.shields.io/badge/Try%20the%20demo-a84b00?style=for-the-badge)](https://anasarfeen123.github.io/MusicalTerm/)

[![Tests](https://github.com/Anasarfeen123/MusicalTerm/actions/workflows/check.yml/badge.svg)](https://github.com/Anasarfeen123/MusicalTerm/actions/workflows/check.yml) [![PyPI](https://img.shields.io/pypi/v/musicalterm)](https://pypi.org/project/musicalterm/) [![Licence: MIT](https://img.shields.io/badge/licence-MIT-59636e)](https://github.com/Anasarfeen123/MusicalTerm/blob/main/LICENSE)

![MusicalTerm playing a song in Kitty, with the album cover on the left and the player on the right](https://raw.githubusercontent.com/Anasarfeen123/MusicalTerm/main/docs/screenshot.png)

</div>

## Install

You need Linux or macOS (on Windows, use WSL), Python 3.10 or newer, and [mpv](https://mpv.io), which plays the sound:

| System | Command |
|---|---|
| Fedora | `sudo dnf install mpv` |
| Ubuntu, Debian | `sudo apt install mpv python3-venv` |
| Arch | `sudo pacman -S mpv` |
| macOS | `brew install mpv` |

Then install MusicalTerm. The [script](https://github.com/Anasarfeen123/MusicalTerm/blob/main/install.sh) puts it in its own folder in your home directory and needs no sudo:

```sh
curl -fsSL https://anasarfeen123.github.io/MusicalTerm/install.sh | sh
```

Or, with pipx:

```sh
pipx install musicalterm
```

To get a new version, use `pipx upgrade musicalterm`, or run the script again. To remove it, use `pipx uninstall musicalterm`, or for the script:

```sh
curl -fsSL https://anasarfeen123.github.io/MusicalTerm/install.sh | sh -s -- --uninstall
```

## Use

```sh
musicalterm                       # opens the search box
musicalterm "scott joplin"        # searches
musicalterm https://youtu.be/…    # plays a song or a playlist
musicalterm ~/Music               # plays a folder
musicalterm --playlist evening    # plays a playlist you saved
musicalterm --check               # checks that everything it needs is there
musicalterm --update              # updates yt-dlp, if songs stop loading
```

| Key | | Key | |
|---|---|---|---|
| `Space` | play or pause | `V` | album, dancer or lyrics |
| `N` `B` | next, previous | `T` | change theme |
| `←` `→` | back or forward 10 seconds | `I` | real picture or blocks |
| `↑` `↓` | volume, or move in the queue | `E` | equaliser |
| `O` | open a song or search | `Z` | party mode |
| `Tab` | player or queue | `M` | mute |
| `/` | filter the queue | `?` | all the keys |
| `F` `A` | favourite, show only favourites | `Q` | quit |
| `S` `L` | shuffle, repeat | `G` | even volume between songs |
| `R` | radio: similar songs follow | `K` | large lyrics on or off |
| `,` `.` | lyrics later, sooner | | |

In the queue:

| Key | | Key | |
|---|---|---|---|
| `Enter` | play the chosen song | `X` | remove it |
| `Y` | play it next | `U` | put back what you removed |
| `[` `]` or `Shift` `↑` `↓` | move it up or down | `W` | save the queue as a playlist |

You can also click and scroll. In Kitty, Ghostty and foot, the mouse pointer changes to show what you can click. On Linux, the keyboard's media keys work.

- **Queue.** Search while something is playing and the results open beside your queue: `Enter` plays one now, `Y` plays it next. For a link, folder or playlist, `Tab` adds it to the end of the queue.
- **Radio.** With `R` on, songs like the current one are added before the queue runs out. They come from the mix YouTube makes for a song. For your own files, the title and artist are searched on YouTube first.
- **Playlists.** `W` saves the queue under a name. Your playlists are listed when you press `O`; `Delete` removes one.
- **Sound.** Songs run into each other without a gap, and every song plays at the same loudness. `G` turns the second part off.
- **Covers.** Kitty, Ghostty, WezTerm, iTerm2, Konsole and foot can show the real picture. Other terminals get it in coloured blocks.
- **Themes.** Ember, neon, rose, mono, matrix, and one that takes its colours from the cover.
- **Lyrics.** Each line fills with colour as it is sung, and a click on a line jumps to it. The line being sung is large: in Kitty (0.40 or newer) at twice the size, and elsewhere in letters made of blocks, as long as they have the letters it needs. If the words come too early or late, `,` and `.` move them, and the song remembers. Only the start of a line is known, so the pace within it is a guess. They come from [LRCLIB](https://lrclib.net), which is sent the song's title and artist. For your own files, put a `.lrc` file with the same name beside the song.
- **Equaliser.** It shows the loudness mpv measures in six bands of the music, not a random animation.
- **What it remembers.** Volume, theme, queue, playlists, favourites and recent searches, in `~/.local/state/musicalterm/state.json`.

## Before you use it with YouTube

Online songs come from YouTube through [yt-dlp](https://github.com/yt-dlp/yt-dlp). This isn't an official way to use YouTube and may go against its terms, so whether to use it is your call. YouTube also changes often, so songs can stop loading until yt-dlp catches up; `musicalterm --update` usually fixes that. MusicalTerm plays songs and doesn't save them.

## Work on it

```sh
git clone https://github.com/Anasarfeen123/MusicalTerm && cd MusicalTerm
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest
```

| File in `src/musicalterm` | What it does |
|---|---|
| `app.py` | the queue, playback, keys and background work |
| `view.py`, `themes.py`, `art.py` | how it looks |
| `screen.py`, `pictures.py` | drawing in the terminal, and reading keys |
| `mpv.py` | plays and measures the sound |
| `stage.py`, `letters.py` | the dancer and the party, letters made of blocks |
| `sources.py`, `lyrics.py` | finds songs, covers and lyrics |
| `mpris.py`, `store.py` | media keys, and what it remembers |

The website is in `site`. Its demo is recorded from the app's own drawing code by `tools/record_demo.py` each time the site is published. The songs in it are listed in `site/demo/songs.json`.

## Licence

[MIT](https://github.com/Anasarfeen123/MusicalTerm/blob/main/LICENSE) for the code. The songs, covers and photograph on the website are not part of it:

- The recordings (1908 to 1911) and their printed covers are out of copyright in the United States, from Wikimedia Commons. The website's footer links to each one.
- The photograph is from [Fortepan](https://commons.wikimedia.org/wiki/File:Hungary,_Hetes_Fortepan_85059.jpg), donated by Nagy Józsefné dr., under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
- The fonts have their [own licences](https://github.com/Anasarfeen123/MusicalTerm/blob/main/site/fonts/LICENSES.txt).

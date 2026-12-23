import random
import re
import pyte
import pytest
from conftest import tracks
from PIL import Image

from musicalterm import art, letters, pictures, screen
from musicalterm.app import Queue
from musicalterm.screen import BIG, Canvas, clean, encode, fit, parse_keys, text_width
from musicalterm.themes import NAMES
from musicalterm.view import MIN_H, MIN_W, View, wrap


def play(app):
    app.queue = Queue(tracks(40))
    app.queue.tracks[1].title = "日本語のとても長い曲名がここに入りますよ🎵 " * 4
    app.prompt = False
    app.play(0)
    app.on_mpv(("loaded", None))
    app.player.props = {"time-pos": 30, "duration": 100}


SIZES = [(48, 44), (70, 34), (MIN_W, MIN_H), (60, 20), (80, 24), (81, 31), (100, 30), (140, 42), (200, 50), (300, 90), (20, 5), (1, 1)]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("theme", NAMES)
def test_every_screen_draws_at_every_size(app, size, theme):
    app.theme = theme
    view = View(app, big=theme in NAMES[::2])
    view.draw(*size)
    play(app)
    app.lyrics = [(0, "one"), (29, "two " * 60), (90, "")]
    for change in ("", "v", "v", "v", "z", "\t", "/", "x"):
        for key in parse_keys(change.encode())[0]:
            app.key(key)
        for _ in range(3):
            app.tick()
            c = view.draw(*size)
        assert all(text_width("".join(cell[0] or " " if cell[3] & BIG else cell[0] for cell in c.cells[y * c.w:(y + 1) * c.w])) == c.w for y in range(c.h))
    app.help = True
    view.draw(*size)
    app.help, app.prompt = False, True
    app.playlists = {f"list {i}": tracks(2) for i in range(30)}
    for app.choice in (-1, 5, 29):
        view.draw(*size)
    app.prompt, app.naming = False, True
    view.draw(*size)
    app.naming, app.results, app.panel = False, tracks(3), "queue"
    view.draw(*size)


def test_the_essentials_show_in_the_smallest_window(app):
    play(app)
    text = View(app).draw(MIN_W, MIN_H).text()
    for part in ("Song 0", "Singer", "PLAYING", "70%", "00:30", "01:40", "UP NEXT"):
        assert part in text


def test_only_changes_are_sent_and_the_terminal_ends_up_right(app):
    play(app)
    view = View(app)
    screen = pyte.Screen(100, 30)
    stream = pyte.Stream(screen)
    old, sizes = None, []
    for i in range(12):
        app.tick()
        app.player.props["time-pos"] = i * 7
        new = view.draw(100, 30)
        data = encode(old, new)
        sizes.append(len(data))
        stream.feed(data)
        old = new
        assert "\n".join(line.rstrip() for line in screen.display) == new.text()
    assert max(sizes[1:]) < sizes[0]


def test_clicks(app):
    play(app)
    view = View(app)
    x, y, w, h, _, _ = next(z for z in view.draw(100, 30) and app.zones if z[4] == ("click", "drag") and z[3] == 2)
    app.key(("mouse", "click", x + w // 2, y + 1))
    assert app.player.calls[-1][0] == "seek" and 45 <= app.player.calls[-1][1] <= 55


def test_the_pointer_says_what_a_click_would_do(app):
    view = View(app)

    def over(kinds):
        x, y, w, h, _, _ = next(z for z in app.zones if z[4] == kinds)
        app.key(("mouse", "move", x + w // 2, y + h // 2))
        return app.pointer()
    view.draw(100, 30)
    assert over(("text",)) == "text"
    app.busy = "looking"
    assert app.pointer() == "progress"
    app.busy = ""
    play(app)
    view.draw(100, 30)
    assert over(("click",)) == "pointer" and over(("click", "drag")) == "ew-resize"
    app.key(("mouse", "move", 50, 7))
    assert app.pointer() == "default"
    assert parse_keys(b"\x1b[<35;3;4M")[0] == [("mouse", "move", 2, 3)]


def test_every_key_can_be_read_in_a_small_window(app):
    from musicalterm.view import KEYS
    play(app)
    app.key("?")
    seen = ""
    for _ in range(len(KEYS)):
        seen += View(app).draw(MIN_W, MIN_H).text()
        app.key("down")
    assert all(what in seen for _, what in KEYS)


def test_song_titles_cannot_control_the_terminal():
    assert clean("a\x1b]2;bad\x07\nb\u202e") == "a ]2;bad b"
    assert text_width(fit("日本語" * 9, 10)) <= 10


def test_keys():
    assert parse_keys(b"a\x1b[A\x1bOB\x1b[1;5C\x1b[5~\r\t\x7f \xc3\xa9")[0] == ["a", "up", "down", "right", "pageup", "enter", "tab", "backspace", " ", "é"]
    assert parse_keys(b"\x1b[<64;3;4M\x1b[<0;1;2M\x1b[<0;1;2m")[0] == [("mouse", "wheelup", 2, 3), ("mouse", "click", 0, 1)]
    assert parse_keys(b"\x1b[200~https://x\nq\x1b[201~")[0] == [("paste", "https://x q")]
    assert parse_keys(b"\x1b")[0] == ["esc"]
    assert parse_keys(b"\x1b[1;2A\x1b[1;2B")[0] == ["shift-up", "shift-down"]
    assert parse_keys(b"\x1b[", final=False) == ([], b"\x1b[")
    assert parse_keys(b"\x1b_Gi=31;OK\x1b\\n")[0] == ["n"]


def test_which_pictures_a_terminal_can_show():
    assert pictures.method(b"\x1b_Gi=31;OK\x1b\\\x1b[6;22;11t\x1b[?62;c", {}) == ("kitty", (11, 22))
    assert pictures.method(b"\x1b[?62;4;22c", {})[0] == "sixel"
    assert pictures.method(b"\x1b[?64;1;2c", {})[0] is None
    assert pictures.method(b"", {"TERM_PROGRAM": "iTerm.app"})[0] == "iterm"
    assert pictures.leftover(b"q\x1b_Gi=31;OK\x1b\\\x1b[6;22;11t\x1b[?62;4c") == b"q"


@pytest.mark.parametrize("kind", ["kitty", "iterm", "sixel"])
def test_pictures_are_complete(kind):
    text = pictures.show(kind, Image.effect_noise((64, 64), 60).convert("RGB"), 2, 3, 10, 5, (10, 20))
    assert text.startswith("\x1b[4;3H") and text.endswith({"kitty": "\x1b\\", "iterm": "\x07", "sixel": "\x1b\\"}[kind])
    if kind == "kitty":
        assert text.count("m=0;") == 1


def test_a_real_picture_replaces_the_blocks_except_under_help(app):
    play(app)
    app.cover = Image.new("RGB", (640, 640), "red")
    view = View(app, "kitty", (10, 20))
    assert view.draw(120, 40).picture
    app.help = True
    assert view.draw(120, 40).picture is None
    app.help, app.real_pictures = False, False
    assert view.draw(120, 40).picture is None


def test_wide_covers():
    wide = Image.new("RGB", (1280, 720), (90, 90, 90))
    wide.paste((250, 0, 0), (280, 0, 1000, 720))
    assert art.square(wide).getpixel((5, 5)) == (250, 0, 0)  # empty sides: only the square cover is kept
    busy = Image.effect_noise((1280, 720), 120).convert("RGB")
    assert art.square(busy).size == (640, 640)
    assert art.tint(Image.new("RGB", (640, 640), "black")) is None


def test_canvas_edges():
    c = Canvas(4, 2)
    c.put(3, 0, "日")
    c.put(-1, 1, "abcdef")
    c.put(0, 9, "x")
    assert c.text() == "\nbcde"


def terminal(data, w, h, cells=None):
    """A terminal that knows letters of double size. They may only be removed by erasing them:
    Kitty does odd things when a part of one is written over."""
    cells = {} if cells is None or "\x1b[2J" in data else dict(cells)  # (x, y): (letter, look, the corner of its block)
    x = y = 0
    look = ""

    def wipe(at):
        if at in cells:
            corner = cells[at][2]
            block = [k for k, v in cells.items() if v[2] == corner]
            assert end == "X" or corner == (x, y) or len(block) == 1, "wrote over a part of a large letter"
            for k in block:
                del cells[k]
    for m in re.finditer(r"\x1b\[([\d;]*)([A-Za-z])|\x1b\]66;s=2;([^\x07]*)\x07|(.)", data, re.S):
        args, end, big, ch = m.groups()
        if end == "H":
            y, x = (int(v) - 1 for v in args.split(";"))
        elif end == "m":
            look = args
        elif end == "X":
            for i in range(int(args)):
                if (x + i, y) in cells and cells[x + i, y][2][1] == y:
                    wipe((x + i, y))
        elif big or ch:
            block = [(x + i, y + j) for i in range(2) for j in range(2)] if big else [(x, y)]
            for at in block:
                wipe(at)
            for at in block:
                cells[at] = (big or ch, look, (x, y))
            x += len(block) // 2 or 1
    return {k: v for k, v in cells.items() if v[0] != " " or "48;" in v[1]}


def test_big_letters_survive_every_change():
    dice, w, h = random.Random(3), 24, 9
    old, shown = None, None
    for _ in range(600):
        c = Canvas(w, h)
        for y in range(h):
            c.put(0, y, "".join(dice.choice("ab ") for _ in range(w)), (9, 9, 9), dice.choice([None, (1, 2, 3)]))
        for y in dice.sample([dice.randrange(0, 3), dice.randrange(5, 8)], dice.randrange(3)):
            shift = dice.choice([0, 1])
            for i in range(dice.randrange(1, 9)):
                c.put_big(shift + i * 2, y, dice.choice("XYZ"), (200, dice.choice([0, 9]), 0))
        shown = terminal(encode(old, c), w, h, shown)
        assert shown == terminal(encode(None, c), w, h)
        old = c


def test_the_line_being_sung_is_large_where_the_terminal_can(app):
    play(app)
    app.view, app.lyrics = "lyrics", [(0, "before"), (29, "sing this one"), (90, "after")]

    def large(view):
        c = view.draw(140, 42)
        return "".join(cell[0] for cell in c.cells if cell[3] & BIG)
    assert large(View(app)) == ""
    view = View(app, big=True)
    assert large(view) == "sing this one"
    app.view = "album"
    assert large(view) == "sing this one"
    app.help = True
    assert large(view) == ""


def test_asking_about_big_letters():
    assert pictures.big_letters(b"\x1b[1;1R\x1b[1;3R\x1b[?62c") and not pictures.big_letters(b"\x1b[1;1R\x1b[1;1R\x1b[?62c")
    assert not pictures.big_letters(b"\x1b[?62c") and pictures.leftover(b"q\x1b[1;1R\x1b[1;3R\x1b[?62c") == b"q"


def test_accents_stay_with_their_letter():
    c = Canvas(6, 1)
    c.put(0, 0, "कुe\u0301x")
    assert c.text() == "कुe\u0301x"


@pytest.fixture
def widths():
    yield screen.learn
    screen.learn([])


def test_letters_of_other_scripts_take_the_cells_kitty_gives_them(widths):
    # Measured in Kitty 0.47.
    for text, cells in {"तुम ही हो": 6, "क्षत्रिय": 3, "ज़िंदगी": 3, "தமிழ்": 3, "வாழ்க்கை": 4, "తెలుగు": 3, "ಕನ್ನಡ": 4, "മലയാളം": 4, "বাংলা": 2,
                        "ਪੰਜਾਬੀ": 3, "ગુજરાતી": 4, "ไทยน้ำ": 4, "한국어": 6, "が": 2, "👨‍👩‍👧": 2, "❤️": 2, "🇮🇳": 2, "👍🏽": 2, "e\u0301": 1}.items():
        assert text_width(clean(text)) == cells, text
    widths([2, 2, 4, 1])  # an older terminal
    assert text_width("कि") == 2 and text_width("क्य") == 2 and text_width("👍🏽") == 4 and text_width("❤️") == 1
    assert "".join(ch for ch, _ in screen.letters("क्षत्रिय")) == "क्षत्रिय"


def test_a_long_title_in_any_script_is_cut_between_letters(widths):
    for text in ("ज़िंदगी" * 9, "வாழ்க்கை" * 9, "👨‍👩‍👧" * 9):
        for w in range(2, 30):
            assert text_width(fit(text, w)) <= w
            assert "".join(wrap(text, w)) == text and all(text_width(line) <= w for line in wrap(text, w))


def test_asking_how_wide_letters_are():
    assert pictures.widths(b"\x1b[1;1R\x1b[1;3R\x1b[1;2R\x1b[1;2R\x1b[1;3R\x1b[1;3R\x1b[?62c") == [1, 1, 2, 2] and pictures.widths(b"") == []


def test_block_letters():
    assert all(len(rows) == 8 and len(set(map(len, rows))) == 1 for rows in map(letters.glyph, letters.GLYPHS))
    assert letters.can("Señor, wíth “quotes”… e\u0301") and not letters.can("तुम") and not letters.can("Éa")
    assert letters.width("il") == 4


def test_the_line_being_sung_is_built_of_blocks_elsewhere(app):
    play(app)
    app.view, app.lyrics = "lyrics", [(0, "before"), (29, "sing this one"), (90, "after")]
    assert "sing this one" not in View(app).draw(140, 42).text()
    app.key("k")
    assert "sing this one" in View(app).draw(140, 42).text()
    app.key("k")
    app.lyrics[1] = (29, "तुम ही हो")
    assert "तुम ही हो" in View(app).draw(140, 42).text()


def test_covering_half_a_wide_letter_leaves_no_half():
    c = Canvas(8, 1)
    c.put(0, 0, "日本語字")
    c.put(3, 0, "xy")
    assert c.text() == "日 xy 字"
    c.clear(1, 0, 6, 1)
    assert c.text() == "" and len(c.cells) == 8


INDIAN = ("ज़िंदगी की परीक्षा, है ok", "வாழ்க்கை ஒரு பாடல் சோதனை", "తెలుగు పాట", "ಕನ್ನಡ ಹಾಡು", "മലയാളം ഗാനം", "বাংলা গান", "ਪੰਜਾਬੀ ਗੀਤ", "ગુજરાતી ગીત", "ଓଡ଼ିଆ ଗୀତ", "සිංහල ගීතය")


def test_words_of_indian_scripts_are_drawn_whole_where_the_terminal_can(widths):
    widths([1, 1, 2, 2], words=True)
    for text in INDIAN:
        parts = screen.letters(text)
        assert "".join(piece for piece, _ in parts) == text
        assert all(1 <= w <= 7 and text_width(piece) == w for piece, w in parts)
    c = Canvas(20, 3)
    c.put(0, 0, "की ok", (1, 1, 1))
    c.put_big(0, 1, "की", (1, 1, 1))
    sent = encode(None, c)
    n = text_width("की")
    assert f"\x1b]66;w={text_width('की ')};की \x07" in sent and f"\x1b]66;s=2:w={n};की\x07" in sent

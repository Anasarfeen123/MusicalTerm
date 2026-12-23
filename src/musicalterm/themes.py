"""Colours. The numbers are the original themes' entries in the terminal's 256-colour table."""

import colorsys

from .screen import mix, rgb256

_T = {
    #          accent white green title status cyan magenta orange pink gold
    "ember":  (214, 255, 150, 214, 203, 216, 183, 208, 205, 220),
    "neon":   (81, 255, 118, 45, 203, 159, 213, 208, 198, 226),
    "rose":   (211, 255, 156, 213, 196, 219, 177, 215, 200, 221),
    "mono":   (250, 255, 248, 255, 209, 252, 247, 252, 246, 255),
    "matrix": (46, 82, 118, 46, 226, 122, 82, 148, 154, 190),
}
NAMES = [*_T, "album"]  # "album" takes its colours from the cover


class Palette:
    def __init__(self, name="ember", tint=None):
        base = _T.get(name, _T["ember"])
        self.accent, self.white, self.green, self.title, self.status, self.cyan, self.magenta, self.orange, self.pink, self.gold = map(rgb256, base)
        self.dim, self.faint = (148, 148, 148), (68, 68, 72)
        if name == "matrix":
            self.dim, self.faint = (56, 150, 56), (20, 62, 20)
        if name == "album" and tint:
            self.accent = self.title = tint
            h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in tint))
            turn = lambda by: tuple(round(c * 255) for c in colorsys.hls_to_rgb((h + by) % 1, max(l, 0.68), min(1, s + 0.05)))
            self.cyan, self.magenta, self.green, self.pink = turn(0.07), turn(-0.09), turn(0.03), turn(-0.05)

    def ramp(self, t):
        """The banner's three colours, blended from left to right."""
        return mix(self.title, self.cyan, t * 2) if t < 0.5 else mix(self.cyan, self.magenta, t * 2 - 1)


def rainbow(t):
    t = round(t * 48) / 48  # in steps, so most of the screen stays the same from frame to frame
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(t % 1, 0.62, 1.0))

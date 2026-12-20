#!/usr/bin/env python3
"""Draw text onto a dithered frame image, as crisp pure black/white ink.

Fonts: "sans" (Inter), "dots" (built-in 5×7 dot matrix), "cursive" (Playwrite DE LA, a school
cursive close to the Swiss Schnürlischrift). Text colour is picked automatically from the photo
underneath: per line ("line"), per letter ("letter"), optionally with a contrasting outline.

    ~/.virtualenvs/pimoroni/bin/python text_overlay.py photo.jpg --mode letter [--outline] [--preview out.png]
"""

import argparse
import pathlib
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageStat

import show_image

FONT_DIR = pathlib.Path(__file__).parent / "fonts"
BLACK, WHITE = 0, 1  # ink indices (show_image.INK_NAMES)

# ---------- dot-matrix font (5×7, plus 2 rows above for umlaut dots) ----------
_G = {
    "A": [" ### ", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],
    "B": ["#### ", "#   #", "#   #", "#### ", "#   #", "#   #", "#### "],
    "C": [" ### ", "#   #", "#    ", "#    ", "#    ", "#   #", " ### "],
    "D": ["#### ", "#   #", "#   #", "#   #", "#   #", "#   #", "#### "],
    "E": ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#####"],
    "F": ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#    "],
    "G": [" ### ", "#   #", "#    ", "# ###", "#   #", "#   #", " ####"],
    "H": ["#   #", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],
    "I": [" ### ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "J": ["  ###", "   # ", "   # ", "   # ", "   # ", "#  # ", " ##  "],
    "K": ["#   #", "#  # ", "# #  ", "##   ", "# #  ", "#  # ", "#   #"],
    "L": ["#    ", "#    ", "#    ", "#    ", "#    ", "#    ", "#####"],
    "M": ["#   #", "## ##", "# # #", "# # #", "#   #", "#   #", "#   #"],
    "N": ["#   #", "#   #", "##  #", "# # #", "#  ##", "#   #", "#   #"],
    "O": [" ### ", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],
    "P": ["#### ", "#   #", "#   #", "#### ", "#    ", "#    ", "#    "],
    "Q": [" ### ", "#   #", "#   #", "#   #", "# # #", "#  # ", " ## #"],
    "R": ["#### ", "#   #", "#   #", "#### ", "# #  ", "#  # ", "#   #"],
    "S": [" ####", "#    ", "#    ", " ### ", "    #", "    #", "#### "],
    "T": ["#####", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  "],
    "U": ["#   #", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],
    "V": ["#   #", "#   #", "#   #", "#   #", "#   #", " # # ", "  #  "],
    "W": ["#   #", "#   #", "#   #", "# # #", "# # #", "# # #", " # # "],
    "X": ["#   #", "#   #", " # # ", "  #  ", " # # ", "#   #", "#   #"],
    "Y": ["#   #", "#   #", " # # ", "  #  ", "  #  ", "  #  ", "  #  "],
    "Z": ["#####", "    #", "   # ", "  #  ", " #   ", "#    ", "#####"],
    "0": [" ### ", "#   #", "#  ##", "# # #", "##  #", "#   #", " ### "],
    "1": ["  #  ", " ##  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "2": [" ### ", "#   #", "    #", "   # ", "  #  ", " #   ", "#####"],
    "3": ["#####", "   # ", "  #  ", "   # ", "    #", "#   #", " ### "],
    "4": ["   # ", "  ## ", " # # ", "#  # ", "#####", "   # ", "   # "],
    "5": ["#####", "#    ", "#### ", "    #", "    #", "#   #", " ### "],
    "6": ["  ## ", " #   ", "#    ", "#### ", "#   #", "#   #", " ### "],
    "7": ["#####", "    #", "   # ", "  #  ", " #   ", " #   ", " #   "],
    "8": [" ### ", "#   #", "#   #", " ### ", "#   #", "#   #", " ### "],
    "9": [" ### ", "#   #", "#   #", " ####", "    #", "   # ", " ##  "],
    "!": ["  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "     ", "  #  "],
    "?": [" ### ", "#   #", "    #", "   # ", "  #  ", "     ", "  #  "],
    ".": ["     ", "     ", "     ", "     ", "     ", "     ", "  #  "],
    ",": ["     ", "     ", "     ", "     ", "     ", "  #  ", " #   "],
    "-": ["     ", "     ", "     ", " ### ", "     ", "     ", "     "],
    ":": ["     ", "     ", "  #  ", "     ", "     ", "  #  ", "     "],
    "'": ["  #  ", "  #  ", "     ", "     ", "     ", "     ", "     "],
    "♥": ["     ", " # # ", "#####", "#####", " ### ", "  #  ", "     "],
    " ": ["     "] * 7,
}
for _u, _b in (("Ä", "A"), ("Ö", "O"), ("Ü", "U")):
    _G[_u] = _G[_b]
_UMLAUTS = set("ÄÖÜ")


PAD = 12  # room around each glyph for the outline and the background sample


@dataclass
class Glyph:
    mask: Image.Image  # "L", small: just this glyph plus PAD on every side
    x: int             # position of the mask's top-left corner on the panel
    y: int


def _new_glyph(box: tuple[float, float, float, float]) -> tuple[Image.Image, int, int]:
    x, y = int(box[0]) - PAD, int(box[1]) - PAD
    w, h = int(box[2] - box[0]) + 2 * PAD + 2, int(box[3] - box[1]) + 2 * PAD + 2
    return Image.new("L", (w, h), 0), x, y


def _dots_glyphs(text: str, size: int, xy: tuple[int, int]) -> list[Glyph]:
    """`size` = cap height in px. Each glyph is 5 dots wide, 7 tall; umlaut dots sit above."""
    pitch = size / 7
    r = pitch * 0.42
    x0, y0 = xy
    out = []
    for i, ch in enumerate(text.upper()):
        rows = _G.get(ch, _G["?"])
        cells = [(c, ri) for ri, row in enumerate(rows) for c, v in enumerate(row) if v == "#"]
        if ch in _UMLAUTS:
            cells += [(1, -1.6), (3, -1.6)]
        if not cells:
            continue
        centres = [(x0 + (i * 6 + c + 0.5) * pitch, y0 + (ri + 0.5) * pitch) for c, ri in cells]
        box = (min(x for x, _ in centres) - r, min(y for _, y in centres) - r,
               max(x for x, _ in centres) + r, max(y for _, y in centres) + r)
        m, gx, gy = _new_glyph(box)
        d = ImageDraw.Draw(m)
        for cx, cy in centres:
            d.ellipse([cx - gx - r, cy - gy - r, cx - gx + r, cy - gy + r], fill=255)
        out.append(Glyph(m, gx, gy))
    return out


def _ttf(name: str, size: int, weight: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONT_DIR / name), size)
    try:
        axes = font.get_variation_axes()
        font.set_variation_by_axes([weight if a["name"] in (b"Weight", "Weight") else a["default"] for a in axes])
    except (OSError, AttributeError):
        pass
    return font


def _ttf_glyphs(text: str, font: ImageFont.FreeTypeFont, xy, unit: str = "char") -> list[Glyph]:
    """One Glyph per letter, or per word (`unit="word"`) for cursive fonts: their letters only
    join up when a whole word is shaped at once (needs Pillow's raqm layout, i.e. libfribidi)."""
    x0, y0 = xy
    if unit == "word":
        parts, i = [], 0
        for word in text.split(" "):
            if word:
                parts.append((i, word))
            i += len(word) + 1
    else:
        parts = [(i, ch) for i, ch in enumerate(text) if not ch.isspace()]
    out = []
    for i, part in parts:
        x = x0 + font.getlength(text[:i])
        box = font.getbbox(part)
        m, gx, gy = _new_glyph((x + box[0], y0 + box[1], x + box[2], y0 + box[3]))
        ImageDraw.Draw(m).text((x - gx, y0 - gy), part, font=font, fill=255)
        out.append(Glyph(m, gx, gy))
    return out


def glyphs(text: str, style: str, size: int, xy) -> list[Glyph]:
    if style == "dots":
        return _dots_glyphs(text, size, xy)
    if style == "sans":
        return _ttf_glyphs(text, _ttf("Inter.ttf", size, 700), xy)
    if style == "cursive":
        return _ttf_glyphs(text, _ttf("PlaywriteDELA.ttf", size, 400), xy, unit="word")
    raise ValueError(style)


def _merge(gs: list[Glyph]) -> Glyph:
    """Combine several glyphs into one (for "one colour per line")."""
    x0, y0 = min(g.x for g in gs), min(g.y for g in gs)
    x1 = max(g.x + g.mask.width for g in gs)
    y1 = max(g.y + g.mask.height for g in gs)
    m = Image.new("L", (x1 - x0, y1 - y0), 0)
    for g in gs:
        region = (g.x - x0, g.y - y0)
        m.paste(ImageChops.lighter(m.crop((*region, region[0] + g.mask.width, region[1] + g.mask.height)), g.mask), region)
    return Glyph(m, x0, y0)


def _ink_for(photo_l: Image.Image, g: Glyph, threshold: int = 135) -> int:
    """Black on light backgrounds, white on dark ones (judged on the glyph plus a ring around it)."""
    area = g.mask.filter(ImageFilter.MaxFilter(15))
    bg = photo_l.crop((g.x, g.y, g.x + g.mask.width, g.y + g.mask.height))
    return BLACK if ImageStat.Stat(bg, mask=area).mean[0] > threshold else WHITE


def draw_text(panel: Image.Image, photo: Image.Image, text: str, *, style: str, size: int, xy,
              mode: str = "letter", outline: int = 0) -> None:
    """Draw onto `panel` (dithered "P" image), choosing colours from `photo` (RGB, same size)."""
    gs = glyphs(text, style, size, xy)
    if not gs:
        return
    photo_l = photo.convert("L")
    if mode == "line":
        gs = [_merge(gs)]
        inks = [_ink_for(photo_l, gs[0])] * len(gs)
    else:
        inks = [_ink_for(photo_l, g) for g in gs]
    binarize = lambda m: m.point(lambda v: 255 if v >= 128 else 0)
    if outline:
        for g, ink in zip(gs, inks):
            halo = g.mask.filter(ImageFilter.MaxFilter(outline * 2 + 1))
            panel.paste(WHITE if ink == BLACK else BLACK, (g.x, g.y, g.x + g.mask.width, g.y + g.mask.height), binarize(halo))
    for g, ink in zip(gs, inks):
        panel.paste(ink, (g.x, g.y, g.x + g.mask.width, g.y + g.mask.height), binarize(g.mask))


def demo(photo_path: pathlib.Path, mode: str, outline: int) -> Image.Image:
    photo = show_image.prepare(photo_path)
    panel = show_image.dither(photo)
    draw_text(panel, photo, "Hoi zäme! Schöni Grüess", style="sans", size=110, xy=(60, 50), mode=mode, outline=outline)
    draw_text(panel, photo, "SCHÖNI GRÜESS ♥", style="dots", size=120, xy=(60, 520), mode=mode, outline=outline)
    draw_text(panel, photo, "Hoi zäme, schöni Grüess", style="cursive", size=100, xy=(60, 930), mode=mode, outline=outline)
    return panel


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", type=pathlib.Path)
    p.add_argument("--mode", choices=["line", "letter"], default="letter")
    p.add_argument("--outline", type=int, default=0, help="outline width in px (0 = none)")
    p.add_argument("--preview", type=pathlib.Path)
    args = p.parse_args()
    panel = demo(args.file, args.mode, args.outline)
    if args.preview:
        panel.convert("RGB").save(args.preview)
        print(f"Saved preview to {args.preview}")
        return
    print("Refreshing display (takes a while)...")
    show_image.show(panel)


if __name__ == "__main__":
    main()

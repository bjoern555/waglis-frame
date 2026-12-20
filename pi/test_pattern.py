#!/usr/bin/env python3
"""Show a colour test pattern to see how the Spectra 6 panel renders colours.

Rows: the 6 pure inks (no dithering) · hue sweep · pastel hue sweep · grey ramp · named test colours.
Everything except the first row is dithered exactly like photos are (show_image.dither).

    ~/.virtualenvs/pimoroni/bin/python test_pattern.py [--preview out.png]
"""

import argparse
import colorsys
import pathlib

from PIL import Image, ImageDraw, ImageFont

import show_image

W, H = show_image.RESOLUTION
TEST_COLOURS = [("violet", (143, 0, 255)), ("purple", (128, 0, 128)), ("lavender", (181, 126, 220)),
                ("pink", (255, 105, 180)), ("orange", (255, 140, 0)), ("brown", (139, 90, 43)),
                ("skin", (224, 172, 140)), ("sky", (135, 206, 235)), ("cyan", (0, 200, 220)),
                ("navy", (20, 30, 110))]


def font(size: int) -> ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def build() -> Image.Image:
    rgb = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(rgb)

    # Row 2: hue sweep (full colour), row 3: pastel sweep, row 4: grey ramp.
    for x in range(W):
        h = x / W
        d.line([(x, 260), (x, 450)], fill=tuple(int(c * 255) for c in colorsys.hsv_to_rgb(h, 1, 1)))
        d.line([(x, 460), (x, 650)], fill=tuple(int(c * 255) for c in colorsys.hsv_to_rgb(h, 0.4, 1)))
        g = int(255 * x / (W - 1))
        d.line([(x, 660), (x, 850)], fill=(g, g, g))

    # Row 5: named test colours.
    cw = W // len(TEST_COLOURS)
    for i, (_, c) in enumerate(TEST_COLOURS):
        d.rectangle([i * cw, 860, (i + 1) * cw - 1, 1130], fill=c)

    img = show_image.dither(rgb)

    # Row 1: pure inks, drawn directly as palette indices (no dithering).
    d = ImageDraw.Draw(img)
    sw = W // len(show_image.INK_NAMES)
    for i, name in enumerate(show_image.INK_NAMES):
        d.rectangle([i * sw, 0, (i + 1) * sw - 1, 250], fill=i)
        d.text((i * sw + 16, 200), name, fill=1 if name in ("black", "blue", "red", "green") else 0, font=font(36))
    d.rectangle([0, 1130, W, H], fill=1)
    for i, (name, _) in enumerate(TEST_COLOURS):
        d.text((i * cw + 12, 1140), name, fill=0, font=font(32))
    d.text((16, 270), "hue", fill=0, font=font(32))
    d.text((16, 470), "pastel", fill=0, font=font(32))
    return img


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--preview", type=pathlib.Path, help="save instead of showing")
    args = p.parse_args()

    img = build()
    if args.preview:
        img.convert("RGB").save(args.preview)
        print(f"Saved preview to {args.preview}")
        return
    print("Refreshing display (takes a while)...")
    show_image.show(img)


if __name__ == "__main__":
    main()

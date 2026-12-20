#!/usr/bin/env python3
"""Crop an image to 4:3, tune it for the Spectra 6 E-Ink panel and display it.

Usage (on the Pi):
    ~/.virtualenvs/pimoroni/bin/python show_image.py photo.jpg
    ~/.virtualenvs/pimoroni/bin/python show_image.py photo.jpg --preview out.png   # no display
"""

import argparse
import pathlib
import sys

from PIL import Image, ImageEnhance, ImageOps

RESOLUTION = (1600, 1200)  # Inky Impression 13.3" Spectra 6

# The 6 inks, in the order the inky driver expects for palette ("P") images.
INK_NAMES = ["black", "white", "yellow", "red", "blue", "green"]
IDEAL_INKS = [(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0), (0, 0, 255), (0, 255, 0)]
# What the inks really look like on this panel: sampled from 2 photos of test_pattern.py
# (2026-12-18), white-balanced so the panel's white = 255. Dithering against these colours
# (instead of the driver's built-in guess) picks much better dot mixes.
MEASURED_INKS = [(34, 26, 35), (255, 255, 255), (255, 250, 14), (155, 37, 20), (37, 74, 188), (74, 100, 87)]


def load(path: pathlib.Path, size: tuple[int, int]) -> Image.Image:
    img = Image.open(path)
    # For JPEGs, let the decoder downscale while loading: saves a lot of RAM on the Pi Zero.
    # draft() keeps the image >= the requested size, so the crop below never upscales unnecessarily.
    img.draft("RGB", size)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        background = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(background, img)
    return img.convert("RGB")


def crop_to_fit(img: Image.Image, size: tuple[int, int], centering: tuple[float, float]) -> Image.Image:
    """Crop to the target aspect ratio (no distortion), then resize to the exact size."""
    return ImageOps.fit(img, size, method=Image.Resampling.LANCZOS, centering=centering)


def optimize(img: Image.Image, contrast: float, saturation: float, brightness: float, sharpness: float) -> Image.Image:
    """Make the image hold up better after dithering to the 6 muted ink colours."""
    # Stretch the tonal range, ignoring the most extreme 0.5 % of pixels at each end.
    img = ImageOps.autocontrast(img, cutoff=0.5, preserve_tone=True)
    img = ImageEnhance.Brightness(img).enhance(brightness)
    img = ImageEnhance.Contrast(img).enhance(contrast)
    img = ImageEnhance.Color(img).enhance(saturation)
    img = ImageEnhance.Sharpness(img).enhance(sharpness)
    return img


def dither(img: Image.Image, inks: list[tuple[int, int, int]] = MEASURED_INKS) -> Image.Image:
    """Floyd–Steinberg dither to the 6 inks. Returns a "P" image whose palette is `inks`,
    so saving it gives a preview of what the panel will roughly look like."""
    pal = Image.new("P", (1, 1))
    pal.putpalette([c for rgb in inks for c in rgb])
    out = img.convert("RGB").quantize(len(inks), palette=pal, dither=Image.Dither.FLOYDSTEINBERG)
    assert max(out.getextrema()) < len(inks)
    return out


def prepare(path: pathlib.Path, *, portrait: bool = False, center: tuple[float, float] = (0.5, 0.5),
            contrast: float = 1.2, saturation: float = 1.4, brightness: float = 1.0,
            sharpness: float = 1.3) -> Image.Image:
    """Load, crop and optimize an image; returns a panel-sized (1600×1200) RGB image."""
    w, h = RESOLUTION
    target = (h, w) if portrait else (w, h)
    img = load(path, target)
    img = crop_to_fit(img, target, center)
    img = optimize(img, contrast, saturation, brightness, sharpness)
    if portrait:
        img = img.rotate(90, expand=True)
    return img


def show(img: Image.Image) -> None:
    """Send an image to the display and refresh it (blocks for ~30 s).

    RGB images are dithered here with the measured ink colours. A "P" image must already be
    indexed like INK_NAMES. We hand the driver a palette image with the ideal ink colours,
    so it maps the pixels 1:1 and doesn't dither again."""
    from inky.auto import auto  # imported late so --preview works without the display

    display = auto(ask_user=False)
    if display.resolution != img.size:
        raise ValueError(f"Image is {img.size}, display is {display.resolution}")
    if img.mode != "P":
        img = dither(img)
    img = img.copy()
    img.putpalette([c for rgb in IDEAL_INKS for c in rgb])
    display.set_image(img)
    display.show()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", type=pathlib.Path, help="image file")
    p.add_argument("--contrast", type=float, default=1.2, help="contrast factor (1.0 = unchanged)")
    p.add_argument("--saturation", type=float, default=1.4, help="colour factor (1.0 = unchanged)")
    p.add_argument("--brightness", type=float, default=1.0, help="brightness factor (1.0 = unchanged)")
    p.add_argument("--sharpness", type=float, default=1.3, help="sharpness factor (1.0 = unchanged)")
    p.add_argument("--center", type=float, nargs=2, default=(0.5, 0.5), metavar=("X", "Y"),
                   help="crop anchor, 0..1 each (default: centre)")
    p.add_argument("--portrait", action="store_true",
                   help="frame is mounted in portrait: crop to 3:4 and rotate for the panel")
    p.add_argument("--preview", type=pathlib.Path,
                   help="save a simulation of the panel result here instead of showing it")
    args = p.parse_args()

    if not args.file.is_file():
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1

    img = prepare(args.file, portrait=args.portrait, center=tuple(args.center),
                  contrast=args.contrast, saturation=args.saturation,
                  brightness=args.brightness, sharpness=args.sharpness)

    if args.preview:
        dither(img).convert("RGB").save(args.preview)
        print(f"Saved preview to {args.preview}")
        return 0

    print("Refreshing display (takes a while)...")
    show(img)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
Generate every launcher icon the app needs from one logo file.

    python3 tools/make_icons.py branding/logo.png

The logo is trimmed to its visible pixels, centred, and then placed inside the
Android icon safe zones so no launcher mask (circle, squircle, rounded square)
can clip it:

  • adaptive foreground   the logo's bounding box diagonal fits inside the
                          70dp visible area of the 108dp canvas, so a circular
                          or squircle launcher mask never cuts the mark
  • legacy square icons   logo ~74% of the canvas, white background
  • round icons           logo ~62%, white circle
"""

import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, os.pardir, 'app', 'src', 'main', 'res')

DENSITIES = {'mdpi': 1.0, 'hdpi': 1.5, 'xhdpi': 2.0, 'xxhdpi': 3.0, 'xxxhdpi': 4.0}
BACKGROUND = (255, 255, 255, 255)


def trim(image):
    """Crop away transparent padding around the mark."""
    if image.mode != 'RGBA':
        image = image.convert('RGBA')
    alpha = image.split()[-1]
    box = alpha.getbbox()
    return image.crop(box) if box else image


def fit(logo, box_width, box_height):
    """Scale the logo to fit inside the box, keeping its aspect ratio."""
    scale = min(box_width / logo.width, box_height / logo.height)
    size = (max(1, round(logo.width * scale)), max(1, round(logo.height * scale)))
    return logo.resize(size, Image.LANCZOS)


def ratio_for_circle(logo, canvas_dp, visible_dp):
    """Scale so the logo's bounding-box diagonal fits a circle of visible_dp."""
    import math
    radius = visible_dp / 2.0
    aspect = logo.width / logo.height
    # half diagonal = r  ->  (w/2)^2 + (h/2)^2 = r^2, with w = h * aspect
    half_h = radius / math.sqrt(aspect * aspect + 1)
    width = 2 * half_h * aspect
    return min(0.72, width / canvas_dp)


def centred(logo, canvas_size, ratio, background=None, circle=False):
    canvas = Image.new('RGBA', (canvas_size, canvas_size), (0, 0, 0, 0))
    if background is not None:
        if circle:
            mask = Image.new('L', (canvas_size * 4, canvas_size * 4), 0)
            from PIL import ImageDraw
            ImageDraw.Draw(mask).ellipse((0, 0, canvas_size * 4 - 1, canvas_size * 4 - 1), fill=255)
            mask = mask.resize((canvas_size, canvas_size), Image.LANCZOS)
            canvas.paste(Image.new('RGBA', (canvas_size, canvas_size), background), (0, 0), mask)
        else:
            canvas.paste(Image.new('RGBA', (canvas_size, canvas_size), background), (0, 0))
    target = int(canvas_size * ratio)
    scaled = fit(logo, target, target)
    canvas.alpha_composite(scaled, ((canvas_size - scaled.width) // 2,
                                    (canvas_size - scaled.height) // 2))
    return canvas


def write(image, folder, name, size):
    path = os.path.join(RES, f'mipmap-{folder}')
    os.makedirs(path, exist_ok=True)
    image.resize((size, size), Image.LANCZOS).save(os.path.join(path, name))


def main():
    source = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, os.pardir, 'branding', 'logo.png')
    logo = trim(Image.open(source))
    print(f'logo: {source} -> {logo.size}')

    adaptive_ratio = ratio_for_circle(logo, 108, 70)
    print(f'adaptive foreground ratio: {adaptive_ratio:.3f} of the 108dp canvas')

    for folder, factor in DENSITIES.items():
        legacy = int(48 * factor)
        write(centred(logo, legacy, 0.78, BACKGROUND), folder, 'ic_launcher.png', legacy)
        write(centred(logo, legacy, 0.66, BACKGROUND, circle=True), folder, 'ic_launcher_round.png', legacy)
        foreground = int(108 * factor)
        write(centred(logo, foreground, adaptive_ratio), folder, 'ic_launcher_foreground.png', foreground)
        print(f'  {folder}: {legacy}px legacy/round, {foreground}px adaptive foreground')

    values = os.path.join(RES, 'values')
    os.makedirs(values, exist_ok=True)
    with open(os.path.join(values, 'colors.xml'), 'w', encoding='utf-8') as fh:
        fh.write('<?xml version="1.0" encoding="utf-8"?>\n'
                 '<resources>\n'
                 '    <color name="ic_launcher_background">#FFFFFF</color>\n'
                 '</resources>\n')

    anydpi = os.path.join(RES, 'mipmap-anydpi-v26')
    os.makedirs(anydpi, exist_ok=True)
    adaptive = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@color/ic_launcher_background" />\n'
        '    <foreground android:drawable="@mipmap/ic_launcher_foreground" />\n'
        '</adaptive-icon>\n'
    )
    for name in ('ic_launcher.xml', 'ic_launcher_round.xml'):
        with open(os.path.join(anydpi, name), 'w', encoding='utf-8') as fh:
            fh.write(adaptive)
    print('adaptive icon + colours written')


if __name__ == '__main__':
    main()

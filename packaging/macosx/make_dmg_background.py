#!/usr/bin/env python3
"""Draw the disk image's background: macos_install_background.png (660x400) and macos_install_background@2x.png (1320x800).

Run with Pillow installed: python3 make_dmg_background.py. The Finder window is 660x400 points; the icons sit at
(180, 205) and (480, 205), so the art leaves those spots clear and points from one to the other.
"""
from PIL import Image, ImageDraw, ImageFont

W, H = 660, 400
NAVY, BEAM = (22, 35, 58), (246, 196, 83)
LATO = "/usr/share/fonts/truetype/lato/Lato-%s.ttf"


def draw(scale):
    s = scale * 3                                   # drawn three times as large, then shrunk for smooth edges
    img = Image.new("RGB", (W * s, H * s))
    px = img.load()
    # a soft vertical wash from white to a cool grey-blue
    top, bottom = (252, 253, 255), (228, 234, 243)
    for y in range(H * s):
        t = y / (H * s - 1)
        c = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(W * s):
            px[x, y] = c
    d = ImageDraw.Draw(img, "RGBA")

    def f(style, size):
        return ImageFont.truetype(LATO % style, round(size * s))

    def centered(y, text, font, fill):
        w = d.textlength(text, font=font)
        d.text(((W * s - w) / 2, y * s), text, font=font, fill=fill)

    centered(38, "Lighthouse", f("Light", 34), NAVY + (255,))
    centered(86, "Drag Lighthouse onto Applications to install", f("Regular", 14), (92, 104, 124, 255))

    # a soft white plate under each icon
    for cx in (180, 480):
        box = [(cx - 78) * s, 128 * s, (cx + 78) * s, 288 * s]
        d.rounded_rectangle([box[0], box[1] + 3 * s, box[2], box[3] + 3 * s], radius=26 * s, fill=(22, 35, 58, 10))
        d.rounded_rectangle(box, radius=26 * s, fill=(255, 255, 255, 170), outline=(22, 35, 58, 24), width=max(1, s // 3))

    # the arrow between them, in the lighthouse beam's gold
    y, x0, x1 = 205, 262, 398
    d.line([(x0 * s, y * s), ((x1 - 6) * s, y * s)], fill=BEAM + (255,), width=round(4 * s))
    d.polygon([((x1 + 8) * s, y * s), ((x1 - 12) * s, (y - 12) * s), ((x1 - 12) * s, (y + 12) * s)], fill=BEAM + (255,))

    centered(346, "Open it from Applications or Launchpad. If macOS asks, choose Open.", f("Regular", 12), (122, 133, 152, 255))
    return img.resize((W * scale, H * scale), Image.LANCZOS)


if __name__ == "__main__":
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    draw(1).save(os.path.join(here, "macos_install_background.png"), dpi=(72, 72))
    draw(2).save(os.path.join(here, "macos_install_background@2x.png"), dpi=(144, 144))

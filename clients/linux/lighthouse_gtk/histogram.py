"""RGB histogram of a rendered preview, and how much of it is clipped.

Free of GTK so it can be tested without a display; the editor decodes the
engine's PNG with GdkPixbuf and hands the pixels here.
"""
from collections import Counter
from dataclasses import dataclass, field


@dataclass
class Histogram:
    red: list = field(default_factory=lambda: [0] * 256)
    green: list = field(default_factory=lambda: [0] * 256)
    blue: list = field(default_factory=lambda: [0] * 256)
    pixels: int = 0
    clipped_shadows: int = 0        # pixels with every channel at 0
    clipped_highlights: int = 0     # pixels with any channel at 255

    @property
    def max_count(self):
        return max(max(self.red), max(self.green), max(self.blue), 1)

    @property
    def shadow_fraction(self):
        return self.clipped_shadows / self.pixels if self.pixels else 0.0

    @property
    def highlight_fraction(self):
        return self.clipped_highlights / self.pixels if self.pixels else 0.0


def compute(pixels, width, height, rowstride, channels):
    """Histogram of 8-bit pixel data as GdkPixbuf gives it: rows of `rowstride`
    bytes, `channels` (3 or 4) bytes per pixel, red first."""
    hist = Histogram(pixels=width * height)
    for y in range(height):
        row = pixels[y * rowstride:y * rowstride + width * channels]
        r, g, b = row[0::channels], row[1::channels], row[2::channels]
        for plane, counts in ((r, hist.red), (g, hist.green), (b, hist.blue)):
            for value, n in Counter(plane).items():
                counts[value] += n
        for rv, gv, bv in zip(r, g, b):
            if rv == 255 or gv == 255 or bv == 255:
                hist.clipped_highlights += 1
            if rv == 0 and gv == 0 and bv == 0:
                hist.clipped_shadows += 1
    return hist

"""Print layout maths (no display needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.printing import fit, pixels_for  # noqa: E402

# A4 portrait in points, a 3:2 landscape photo: width-limited, centered, margins kept
x, y, w, h = fit(595, 842, 3000, 2000)
m = 595 * 0.05
assert abs(w - (595 - 2 * m)) < 0.01 and abs(h - w * 2000 / 3000) < 0.01
assert abs(x - m) < 0.01 and abs(y - (842 - h) / 2) < 0.01
# a tall photo on the same page is height-limited
x, y, w, h = fit(595, 842, 2000, 3000)
assert abs(h - (842 - 2 * m)) < 0.01 and abs(w - h * 2 / 3) < 0.01 and abs(x - (595 - w) / 2) < 0.01
# aspect ratio never changes
for iw, ih in ((1, 1), (4, 3), (16, 9), (5, 20)):
    _x, _y, ww, hh = fit(612, 792, iw, ih)
    assert abs(ww / hh - iw / ih) < 1e-9
# pixels: A4 long side minus margins at 300 dpi
assert 3200 < pixels_for(595, 842) < 3300, pixels_for(595, 842)
assert pixels_for(10, 10) == 256, "never absurdly small"
print("printing ok")

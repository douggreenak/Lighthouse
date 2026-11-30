#!/usr/bin/env python3
"""Generate the Lighthouse logo assets into data/pixmaps (run with python3 -I)."""
import math, os, sys
import gi
gi.require_version('Rsvg', '2.0')
from gi.repository import Rsvg
import cairo

OUT = sys.argv[1]  # data/pixmaps directory
NAME = "Lighthouse"
NAVY, BEAM, RED, WHITE = "#16233a", "#f6c453", "#c9382f", "#f1f1f1"

def lighthouse(bg, px=100):
    def xl(y): return 46 - (y - 40) * (6.0 / 48)
    parts = []
    if bg:
        parts.append('<rect x="2" y="2" width="96" height="96" rx="20" fill="%s"/>' % NAVY)
    # light beams
    parts.append('<polygon fill="%s" fill-opacity="0.75" points="50,36 4,24 4,48"/>' % BEAM)
    parts.append('<polygon fill="%s" fill-opacity="0.75" points="50,36 96,24 96,48"/>' % BEAM)
    # tower in four bands
    ys = [40, 52, 64, 76, 88]
    for i in range(4):
        y0, y1 = ys[i], ys[i + 1]
        col = WHITE if i % 2 == 0 else RED
        pts = [(xl(y0), y0), (100 - xl(y0), y0), (100 - xl(y1), y1), (xl(y1), y1)]
        parts.append('<polygon fill="%s" points="%s"/>' % (col, " ".join("%.2f,%.2f" % p for p in pts)))
    # lamp room, roof, base
    parts.append('<rect x="44" y="31" width="12" height="9" fill="%s"/>' % BEAM)
    parts.append('<polygon fill="%s" points="41,31 50,21 59,31"/>' % RED)
    parts.append('<rect x="30" y="88" width="40" height="5" rx="2" fill="#8d96a3"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 100 100">'
            % (px, px) + "".join(parts) + '</svg>')

def wordmark(w, h, size, pw=None, ph=None):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%s" height="%s" viewBox="0 0 %s %s">'
            '<text x="0" y="%s" font-family="Lato, Ubuntu, Segoe UI, Helvetica, Arial, sans-serif" '
            'font-weight="600" font-size="%s" fill="#c6c6c6">%s</text></svg>'
            % (pw or w, ph or h, w, h, h * 0.78, size, NAME))

def write(path, text):
    with open(os.path.join(OUT, path), "w") as f:
        f.write(text)

def png(svg, path, size):
    h = Rsvg.Handle.new_from_data(svg.encode())
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    c = cairo.Context(s)
    c.scale(size / 100.0, size / 100.0)
    h.render_cairo(c)  # deprecated but present in all supported versions
    s.write_to_png(os.path.join(OUT, path))

logo, icon = lighthouse(False, 40), lighthouse(True)
for suffix in ("", "-1", "-2", "-3"):
    write("idbutton%s.svg" % suffix, logo)
    png(logo, "idbutton%s.png" % suffix, 40)
    write("scalable/darktable%s.svg" % suffix, icon)
write("scalable/darktable_macos_icon.svg", icon)
write("dt_text.svg", wordmark(27.26, 4.8213, 4.2, 103.03, 18.222))
write("darktable.svg", wordmark(132.44, 21.47, 20))
for size in (16, 22, 24, 32, 48, 64, 256):
    png(icon, "%dx%d/darktable.png" % (size, size), size)
png(icon, "dt_logo_128x128.png", 128)

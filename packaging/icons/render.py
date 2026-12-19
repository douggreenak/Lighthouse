#!/usr/bin/env python3
"""Render the app icon: python3 render.py in.svg out.png SIZE  (needs python3-gi with Rsvg, and pycairo)."""
import sys, gi
gi.require_version("Rsvg", "2.0")
from gi.repository import Rsvg
import cairo
src, dst, size = sys.argv[1], sys.argv[2], int(sys.argv[3])
h = Rsvg.Handle.new_from_file(src)
w, ht = h.get_intrinsic_size_in_pixels()[1:3]
s = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
c = cairo.Context(s)
c.scale(size / w, size / ht)
vp = Rsvg.Rectangle(); vp.x = 0; vp.y = 0; vp.width = w; vp.height = ht
h.render_document(c, vp)
s.write_to_png(dst)

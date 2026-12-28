#!/usr/bin/env python3
"""The red over a painted mask or an AI selection goes while a mask's adjustment slider is moved or held, and comes back
once it rests. The sliders that move the mask itself leave it alone."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cairo  # noqa: E402
import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from lighthouse_gtk import local, local_overlay as geo  # noqa: E402
from lighthouse_gtk.local_panel import LocalPanel  # noqa: E402
from lighthouse_gtk.mask_overlay import PEEK_MS, MaskOverlay  # noqa: E402

Gtk.init()


def wait(ms):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def red(view):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    view._draw(view, cairo.Context(surface), 200, 200)
    surface.flush()
    return sum(1 for a in bytes(surface.get_data())[3::4] if a)


matte = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
paint = cairo.Context(matte)
paint.set_source_rgb(1, 0, 0)
paint.paint()

brush = local.Adjustment(1, local.default_shape("brush"))
local.begin_stroke(brush.shape, "add")
brush.shape["size"] = 0.1
geo.paint(brush.shape, 60, 100, (0, 0, 200, 200))
geo.paint(brush.shape, 140, 100, (0, 0, 200, 200))
selection = local.Adjustment(2, {"type": "raster", "matte": "x.png"})

for a in (brush, selection):
    view = MaskOverlay(Gtk.Picture(), lambda a=a: a, lambda: None, lambda: None)
    view._rect = lambda: (0, 0, 200, 200)
    view.matte = lambda _a: matte
    assert red(view) > 500, a.kind
    held = [True]
    view.peek(lambda: held[0])
    assert red(view) == 0, a.kind
    wait(PEEK_MS + 200)
    assert red(view) == 0, "held still: it stays away"
    held[0] = False
    wait(PEEK_MS + 200)
    assert red(view) > 500, "back when let go: " + a.kind
    a.set("exposure.exposure", 1.0)
    assert red(view) > 500, "a selection that was adjusted is red again as well"

# the panel says so for what changes the picture, not for what moves the mask


def scales(widget, out):
    child = widget.get_first_child()
    while child:
        if isinstance(child, Gtk.Scale):
            out.append(child)
        scales(child, out)
        child = child.get_next_sibling()
    return out


said = []
panel = LocalPanel(lambda removed=False: None)
panel.on_adjusting = lambda: said.append(True)
panel._add("gradient")
for scale in scales(panel.cards, []):
    name = scale.get_parent().get_first_child().get_first_child().get_label()
    before = len(said)
    scale.set_value(scale.get_adjustment().get_lower() + 1)
    wanted = name in [local.LABELS[s.key] for s in local.SLIDERS if s.key not in local.PARTNERS] + ["Mask strength"]
    assert (len(said) > before) == wanted, name
print("mask peek ok")

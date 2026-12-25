"""The local adjustments panel builds and reports edits (needs a display)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lighthouse_gtk.local_panel import LocalPanel  # noqa: E402

Adw.init()
calls = []
panel = LocalPanel(lambda removed=False: calls.append(removed))
win = Gtk.Window(child=panel)
win.present()
panel._add("gradient")
panel._add("ellipse")
assert [a.k for a in panel.adjustments] == [1, 2] and len(calls) == 2
ctx = GLib.MainContext.default()
for _ in range(100):
    ctx.iteration(False)


def scales(widget, out):
    child = widget.get_first_child()
    while child:
        if isinstance(child, Gtk.Scale):
            out.append(child)
        scales(child, out)
        child = child.get_next_sibling()
    return out


found = scales(panel.cards, [])
assert len(found) == 21 + 21, len(found)       # gradient: 14 effects, then 4 shape + feather + strength; ellipse: 14, then 6 + 2
n = len(calls)
found[14].set_value(30)                         # the gradient's position across
assert abs(panel.adjustments[0].shape["anchor"][0] - 0.3) < 1e-9 and len(calls) == n + 1
found[2].set_value(1.5)                         # its exposure (after temp and tint)
assert abs(panel.adjustments[0].values["exposure.exposure"] - 1.5) < 1e-9
panel._remove(panel.adjustments[1])
assert panel.adjustments[1].removed and calls[-1] is True

# a second shape combined with the mask: shown on the photo, sent with it, removed again
import copy  # noqa: E402

from lighthouse_gtk import local  # noqa: E402

asked = []
panel = LocalPanel(lambda removed=False: calls.append(removed), subject=asked.append)
win.set_child(panel)
panel._add("gradient")
a = panel.selected
n = len(calls)
panel._combine(a, "subtract", "ellipse")
assert [p.op for p in a.parts] == ["subtract"] and len(calls) == n + 1
assert panel.paint_target().shape is a.parts[0].shape
assert [sh.get("op") for sh in a.mask()["shapes"]] == [None, "subtract"]
panel._combine(a, "intersect", "sky")
assert asked == ["sky"] and len(a.parts) == 1
assert panel.add_subject({"type": "raster", "matte": "x.png"}) and len(panel.adjustments) == 1
assert [(p.op, p.kind) for p in a.parts] == [("subtract", "ellipse"), ("intersect", "raster")]
panel._find("subject")                          # a plain one afterward is a mask of its own
assert panel.add_subject({"type": "raster", "matte": "y.png"}) and len(panel.adjustments) == 2
panel.select(a)
assert panel.paint_target() is a
panel._combine(a, "add", "brush")
assert panel.paint_target().adds_only and panel.paint_target().kind == "brush"
was = copy.deepcopy(panel.adjustments)          # an undo step
panel._remove_part(a, a.parts[0])
assert [p.op for p in a.parts] == ["intersect", "add"] and panel.paint_target() is not a
panel._show_part(a, None)
assert panel.paint_target() is a
panel._duplicate(a)
twin = panel.selected
assert twin.k == 3 and len(twin.parts) == 2 and twin.parts[0].shape is not a.parts[0].shape
panel.restore(was, 1)
assert len(panel.selected.parts) == 3 and panel.paint_target() is panel.selected
for _ in range(100):
    ctx.iteration(False)
panel.erasing = True
panel._rebuild()
assert isinstance(panel.paint_target(), local.Eraser)
print("local panel ok")

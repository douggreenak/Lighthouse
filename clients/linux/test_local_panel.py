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
assert len(found) == 20 + 20, len(found)       # gradient: 4 shape + feather + strength + 13 effects; ellipse: 6 + feather + strength + 13
n = len(calls)
found[0].set_value(30)                          # the gradient's position across
assert abs(panel.adjustments[0].shape["anchor"][0] - 0.3) < 1e-9 and len(calls) == n + 1
found[8].set_value(1.5)                         # its exposure (after 4 shape rows, feather, strength, temp, tint)
assert abs(panel.adjustments[0].values["exposure.exposure"] - 1.5) < 1e-9
panel._remove(panel.adjustments[1])
assert panel.adjustments[1].removed and calls[-1] is True
print("local panel ok")

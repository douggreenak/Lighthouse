"""The tone curve panel reacts to the pointer and keys (needs a display)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from lighthouse_gtk.curve_panel import CurvePanel  # noqa: E402

Adw.init()
calls = []
panel = CurvePanel(lambda: calls.append(1))
win = Gtk.Window(child=panel)
win.present()
ctx = GLib.MainContext.default()
for _ in range(100):
    ctx.iteration(False)
w, h = panel.area.get_width(), panel.area.get_height()
assert w > 50 and h > 50

panel._begin(None, w * 0.5, h * 0.3)                       # click on empty space adds a node
assert len(panel.nodes) == 3 and abs(panel.nodes[1][1] - 0.7) < 0.02, panel.nodes
panel._update(None, 0, h * 0.1)                            # dragging it down by 10%
assert abs(panel.nodes[1][1] - 0.6) < 0.02 and len(calls) >= 2
panel._grab = None
panel._pressed(None, 2, w * 0.5, h * 0.4)                  # double-click removes it
assert len(panel.nodes) == 2
panel._grab = 0
n = len(calls)
assert panel._key(None, Gdk.KEY_Up, 0, 0) and panel.nodes[0][1] > 0 and len(calls) == n + 1
panel.set_curve([[0, 0], [0.5, 0.7], [1, 1]], "cubic")
panel._begin(None, w * 0.25, h * 0.6)
assert panel.kind == "cubic", "a curve of another kind, from an older edit, keeps it"
panel._grab = None

# channels: each keeps its own curve, switching them does not count as an edit
panel.set_curve([[0, 0], [0.5, 0.7], [1, 1]], "monotone")
k = len(calls)
panel.channel_dd.set_selected(1)                          # red
assert panel.channel == "red" and panel.nodes == [[0, 0], [1, 1]] and len(calls) == k
panel._begin(None, w * 0.5, h * 0.3)
panel.channel_dd.set_selected(0)
assert panel.channel == "rgb" and abs(panel.nodes[1][1] - 0.7) < 1e-6
cs = panel.curves()
assert len(cs["red"][0]) == 3 and cs["green"][0] == [[0, 0], [1, 1]] and len(cs["rgb"][0]) == 3
print("curve panel ok")

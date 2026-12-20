"""A plain mouse wheel over a slider scrolls the panel and leaves the slider alone; Ctrl+wheel is left to the slider
(needs a display)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk
from lighthouse_gtk import scalekeys

Gtk.init()
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
scales = []
for _ in range(40):
    s = scalekeys.attach(Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -100, 100, 1))
    s.set_value(0); scales.append(s); box.append(s)
sw = Gtk.ScrolledWindow(vexpand=True, child=box)
win = Gtk.Window(child=sw, default_width=300, default_height=300)
win.present()
ctx = __import__("gi").repository.GLib.MainContext.default()
for _ in range(200):
    ctx.iteration(False)


class Fake:        # stands in for the scroll controller
    def __init__(self, widget, state): self.w, self.state = widget, state
    def get_widget(self): return self.w
    def get_current_event_state(self): return self.state


before = sw.get_vadjustment().get_value()
assert scalekeys._scrolled(Fake(scales[3], Gdk.ModifierType(0)), 0, 1) is True
assert sw.get_vadjustment().get_value() > before, "the panel did not scroll"
assert all(s.get_value() == 0 for s in scales), "a slider moved"
assert scalekeys._scrolled(Fake(scales[3], Gdk.ModifierType.CONTROL_MASK), 0, 1) is False, "Ctrl+wheel must reach the slider"
print("scale wheel ok")

"""The colored bar of a slider that starts in the middle: from the neutral value to the thumb, on either side."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from lighthouse_gtk.centered_scale import CenteredScale, bar  # noqa: E402

# a track of 200 px from x = 10 with a thumb of 20 px: its middle goes from 20 to 200
assert bar(-5, 5, 0, 10, 200, 20, 100, 120) is None, "untouched: no bar"
assert bar(-5, 5, 0, 10, 200, 20, 150, 170) == (110, 40), "to the right, up to the thumb"
assert bar(-5, 5, 0, 10, 200, 20, 40, 60) == (60, 50), "to the left, from the thumb"
assert bar(0, 4, 1, 10, 200, 20, 190, 210) == (65, 125), "a neutral value that is not in the middle"
assert bar(1, 1, 1, 10, 200, 20, 0, 20) is None

if Gtk.init_check():
    win = Gtk.Window(default_width=300, default_height=60)
    scale = CenteredScale(0, adjustment=Gtk.Adjustment(value=0, lower=-5, upper=5), draw_value=False, hexpand=True)
    win.set_child(scale)
    win.present()
    loop = GLib.MainLoop()
    GLib.timeout_add(400, loop.quit)
    loop.run()
    assert not scale.get_has_origin()
    track, thumb = scale._parts()
    assert track and thumb
    t = track.compute_bounds(scale)[1]
    outer = thumb.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
    for v in (-5, -2, 0, 3, 5):
        scale.set_value(v)
        GLib.timeout_add(100, loop.quit)
        loop.run()
        s = thumb.compute_bounds(scale)[1]
        middle, want = s.get_x() + s.get_width() / 2, t.get_x() + outer / 2 + (v + 5) / 10 * (t.get_width() - outer)
        assert abs(middle - want) < 1.5, "the bar and the thumb use the same scale: %s %s %s" % (v, middle, want)
    win.destroy()
print("centered scale ok")

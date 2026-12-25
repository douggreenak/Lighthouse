#!/usr/bin/env python3
"""The line over the photo: a hint stays while a click is awaited, other messages go away, and a stopped engine is silent.
Needs a display."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402
from lighthouse_gtk import status_line  # noqa: E402

if not Gtk.init_check():
    print("skipped: no display")
    sys.exit(0)
status_line.SHOWN_S = 1
waiting = [True]
line = status_line.StatusLine(lambda: waiting[0])


def wait(seconds):
    loop = GLib.MainLoop()
    GLib.timeout_add(int(seconds * 1000), loop.quit)
    loop.run()


assert not line.get_visible(), "nothing to say yet"
line.set_text("Click the photo")
wait(2.6)
assert line.get_visible() and line.get_text() == "Click the photo", "a hint went before the click came"
line.clear("something else")
assert line.get_visible(), "only its own message is taken back"
waiting[0] = False
wait(2.2)
assert not line.get_visible() and not line.get_text(), "a message has to go by itself"
line.set_text("Saved")
line.clear("Saved")
assert not line.get_visible()
line.mute()
line.set_text("The engine stopped")
assert not line.get_visible(), "the window says that one"
print("status line ok")

#!/usr/bin/env python3
"""A middle click flags the photo under the pointer, anywhere in its cell, and again takes the flag off; in the
editor it works on the photo being edited (needs an X display, xdotool and an engine).

usage: test_middle_click.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import subprocess
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
if not shutil.which("xdotool"):
    print("skipped: xdotool is not installed")
    sys.exit(0)
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
os.makedirs(tmp + "/photos")
for i in range(6):
    shutil.copy(image, tmp + "/photos/p%d.jpg" % i)
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp + "/photos").result(120)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


def click(x, y):
    p = subprocess.Popen(["xdotool", "mousemove", str(int(x)), str(int(y)), "sleep", "0.05", "click", "2"])
    while p.poll() is None:
        pump(20)
    pump(150)


def wait(done, seconds=60):
    """Pump until done() is true: a busy build machine needs longer than any fixed pause."""
    end = GLib.get_monotonic_time() + seconds * 1000000
    while not done() and GLib.get_monotonic_time() < end:
        pump(100)


def flagged():
    return sorted(i["imgid"] for i in eng.call("list_images").result(60).json if i.get("flagged"))


class App(Adw.Application):
    def do_activate(self):
        try:
            w = A.LibraryWindow(self, eng)
            w.set_default_size(1100, 750)
            w.present()
            pump(3000)
            subprocess.run(["xdotool", "search", "--name", "Lighthouse", "windowmove", "0", "0"], capture_output=True)
            pump(800)
            # the first cell, clicked on its picture and right at its edge
            cell = w.grid.get_first_child()
            ok, b = cell.compute_bounds(w)
            assert ok
            photo = None
            child = cell.get_first_child()
            photo = child._item.get_item()
            states = [photo.flagged]        # every change of the flag, however late the click arrives
            photo.connect("notify::flagged", lambda p, _: states.append(p.flagged) if p.flagged != states[-1] else None)
            ox, oy = w.get_surface_transform()
            for x, y in ((b.get_width() / 2, b.get_height() / 2), (3, b.get_height() / 2), (b.get_width() / 2, b.get_height() - 3)):
                before, seen = photo.flagged, len(states)
                click(b.get_x() + ox + x, b.get_y() + oy + y)
                wait(lambda: len(states) > seen, 10)
                got = w.grid.pick(*w.translate_coordinates(w.grid, b.get_x() + x, b.get_y() + y), Gtk.PickFlags.DEFAULT) if photo.flagged == before else None
                assert photo.flagged != before, "missed at %d,%d: picked %r css %r" % (x, y, got, got and got.get_css_name())
            assert photo.flagged and flagged() == [photo.imgid], flagged()
            # quick clicks, none lost
            seen = len(states)
            for _ in range(5):
                click(b.get_x() + ox + 20, b.get_y() + oy + 20)
            wait(lambda: len(states) >= seen + 5, 10)
            assert not photo.flagged, "five more clicks: off"
            pump(1500)
            assert flagged() == [], flagged()
            w.open_editor(photo)
            pump(2500)
            ok, v = w.editor.scroller.compute_bounds(w)
            click(v.get_x() + ox + v.get_width() / 2, v.get_y() + oy + v.get_height() / 2)
            pump(1500)
            assert flagged() == [photo.imgid], "flagged from the viewer: %s" % flagged()
            print("middle click ok")
            sys.stdout.flush()
            os._exit(0)
        except BaseException:
            import traceback
            traceback.print_exc()
            sys.stdout.flush()
            os._exit(1)


App().run([])

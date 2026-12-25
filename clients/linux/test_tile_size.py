#!/usr/bin/env python3
"""The thumbnail size slider resizes the tiles already on screen (needs a display + engine).

usage: test_mask_overlay.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lighthouse_gtk import app as A, local_overlay as geo  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
shot = sys.argv[3] if len(sys.argv) > 3 else None
tmp = tempfile.mkdtemp()
shutil.copy(image, tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(Adw.Application):
    def do_activate(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(3000)
        def tile():
            c = w.grid.get_first_child()
            while c is not None and not isinstance(c.get_first_child(), Gtk.Overlay):
                c = c.get_next_sibling()
            return c.get_first_child().get_width() if c is not None else 0
        before = tile()
        w.size_scale.set_value(260)
        pump(800)
        after = tile()
        assert before > 0 and after >= 250 and after > before + 60, (before, after)
        # a window that nothing happens in must not be drawn again and again: that is a laptop's battery
        pump(2500)
        frames = []
        clock = w.get_frame_clock()
        seen = clock.connect("after-paint", lambda _c: frames.append(1))
        pump(1500)
        clock.disconnect(seen)
        assert len(frames) < 10, "%d frames drawn while idle" % len(frames)
        if shot:
            Gtk_snapshot(w).save_to_png(shot)
        print("tile size ok", before, after)
        self.quit()


def Gtk_snapshot(win):
    from gi.repository import Graphene
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(snap, win.get_width(), win.get_height())
    node = snap.to_node()
    return win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height()))


App().run([])

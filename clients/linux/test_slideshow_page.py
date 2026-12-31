#!/usr/bin/env python3
"""The slideshow advances on its own, pauses, moves with the keys and leaves on Escape (needs a display + engine) (needs a display + engine).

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
import glob
for i in range(4):                      # four photos, whatever else is beside the sample
    shutil.copy(image, tmp + "/p%d.jpg" % i)
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


def wait(done, seconds=60):
    """Pump until done() is true: a busy build machine needs longer than any fixed pause."""
    end = GLib.get_monotonic_time() + seconds * 1000000
    while not done() and GLib.get_monotonic_time() < end:
        pump(100)


class App(Adw.Application):
    passed = False

    def do_activate(self):
        try:
            self.scenario()
            self.passed = True
        finally:        # a failed assertion must end the app and fail the test, not leave it running or exit 0
            self.quit()

    def scenario(self):
        from gi.repository import Gdk
        from lighthouse_gtk.slideshow import SlideshowPage
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(3000)
        assert w.store.get_n_items() == 4, w.store.get_n_items()
        w.slideshow()
        pump(3500)
        page = w.nav.get_visible_page()
        assert isinstance(page, SlideshowPage), page
        assert page.picture.get_paintable() is not None, "the first photo is up"
        assert page.show.index == 0
        page.show.interval = 2
        page._arm()
        wait(lambda: page.show.index != 0, 15)
        assert page.show.index == 1, "it moved on by itself: %d" % page.show.index
        page._on_key(None, Gdk.KEY_space, 0, 0)
        assert not page.show.playing
        pump(2800)
        assert page.show.index == 1, "paused, it stays"
        page._on_key(None, Gdk.KEY_Right, 0, 0)
        pump(500)
        assert page.show.index == 2
        page._on_key(None, Gdk.KEY_Left, 0, 0)
        assert page.show.index == 1
        if shot:
            import subprocess
            subprocess.run(["import", "-window", "root", shot], check=False)   # the whole screen: the window is full screen
        page._on_key(None, Gdk.KEY_Escape, 0, 0)
        pump(800)
        assert not isinstance(w.nav.get_visible_page(), SlideshowPage), "Escape leaves"
        assert not w.is_fullscreen()
        print("slideshow page ok")


app = App()
app.run([])
sys.exit(0 if app.passed else 1)

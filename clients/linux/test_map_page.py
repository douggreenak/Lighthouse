#!/usr/bin/env python3
"""The map page: place the selected photos with a click, see the pins, click one to select its photo, remove it
(needs a display + engine; tiles come from a fake fetcher, so no network).

usage: test_map_page.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
"""
import glob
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
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A, map_view  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
shot = sys.argv[3] if len(sys.argv) > 3 else None
tmp = tempfile.mkdtemp()
os.environ["XDG_CACHE_HOME"] = tmp + "/cache"
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
for i in range(4):                      # four photos, whatever else is beside the sample
    shutil.copy(image, tmp + "/p%d.jpg" % i)
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)


def png(z, x, y):
    """A tile with a checker, made with ImageMagick so the test needs no network."""
    out = tmp + "/t.png"
    subprocess.run(["convert", "-size", "256x256", "pattern:checkerboard", "-colorize", "40,60,70" if (x + y) % 2 else "70,60,40", out], check=True)
    return open(out, "rb").read()


map_view.TileCache._download = staticmethod(png)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            self._run()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)

    def _run(self):
        w = A.LibraryWindow(self, eng)
        w.set_default_size(1100, 750)
        w.present()
        pump(3000)
        assert w.store.get_n_items() == 4
        w.selection.select_item(0, True)
        w.selection.select_item(1, False)
        w.show_map()
        pump(1500)
        page = w.nav.get_visible_page()
        assert isinstance(page, map_view.MapPage), page
        assert page.map.pins == [] and "No photo" in page.status.get_text(), page.status.get_text()
        page._place(None)
        assert page.map.placing
        # a click at the view's centre lands on the view's centre position
        m = page.map
        la, lo = m._screen_to_ll(m.get_width() / 2, m.get_height() / 2)
        assert abs(la - m.lat) < 1e-6 and abs(lo - m.lon) < 1e-6
        m.placed(64.8378, -147.7164)
        pump(1500)
        assert len(m.pins) == 2, m.pins
        assert "2 photos with a position" in page.status.get_text(), page.status.get_text()
        assert m.zoom >= 10, "the view fits the pins: %d" % m.zoom
        px, py = m._pin_screen(64.8378, -147.7164)
        assert 0 < px < m.get_width() and 0 < py < m.get_height()
        m.zoom_by(1)
        pump(800)
        page._picked([m.pins[0][0]])
        assert [p.imgid for p in w.picked_photos()] == [m.pins[0][0]], "clicking a pin selects its photo"
        if shot:
            pump(1200)
            subprocess.run(["import", "-window", "root", shot], check=False)
        page._clear(None)
        pump(1500)
        assert len(m.pins) == 1, "the picked photo lost its position, the other keeps it"
        assert os.path.isdir(map_view.cache_dir()), "tiles are cached on disk"
        print("map page ok")
        self.quit()


App().run([])

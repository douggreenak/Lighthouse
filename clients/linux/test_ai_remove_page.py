#!/usr/bin/env python3
"""AI Remove end to end: click an object, the AI outlines it, and heal spots are placed over it (needs a display and an
engine built with AI and the model downloaded).

usage: test_ai_remove_page.py ENGINE_BINARY IMAGE X Y [BEFORE.png AFTER.png]
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
px, py = float(sys.argv[3]), float(sys.argv[4])
shots = sys.argv[5:7]
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
shutil.copy(image, tmp + "/p0.jpg")
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)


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
        w.set_default_size(1200, 800)
        w.present()
        pump(3000)
        w.open_editor(w.store.get_item(0))
        pump(5000)
        ed = w.editor
        if shots:
            subprocess.run(["import", "-window", "root", shots[0]], check=False)
        ed.subject.start("remove")
        pump(3000)
        assert ed.mask_view.pick is not None, "waiting for a click"
        ed.mask_view.pick, pick = None, ed.mask_view.pick
        pick(px, py)
        pump(15000)
        spots = ed.spot_panel.spots.spots
        assert spots and all(s.algo == "heal" for s in spots), spots
        assert not ed.local_panel.adjustments, "AI Remove adds spots, not a local adjustment"
        pump(4000)
        if shots:
            subprocess.run(["import", "-window", "root", shots[1]], check=False)
        print("ai remove page ok:", len(spots), "spots")
        self.quit()


App().run([])

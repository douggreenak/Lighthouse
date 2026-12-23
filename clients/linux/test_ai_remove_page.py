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
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
shots = sys.argv[5:7]
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
if len(sys.argv) > 4:
    px, py = float(sys.argv[3]), float(sys.argv[4])
    shutil.copy(image, tmp + "/p0.jpg")
else:
    # no point given: a photo of a small red object on a plain ground, which is what AI Remove is for
    import cairo
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, 3000, 2000)
    cr = cairo.Context(surf)
    cr.set_source_rgb(0.4, 0.5, 0.35)
    cr.paint()
    cr.set_source_rgb(0.86, 0.16, 0.12)
    cr.save()
    cr.translate(1800, 900)
    cr.scale(70, 45)
    cr.arc(0, 0, 1, 0, 6.2832)
    cr.restore()
    cr.fill()
    surf.write_to_png(tmp + "/p0.png")
    px, py = 0.6, 0.45
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)
_models = eng.call("list_ai_models").result(30)
if _models.is_error or not any(m.get("task") == "mask" and m.get("status") == "downloaded" for m in _models.json):
    print("skipped: this engine has no AI, or the mask model is not downloaded")   # not a failure of the app
    sys.stdout.flush()
    os._exit(0)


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

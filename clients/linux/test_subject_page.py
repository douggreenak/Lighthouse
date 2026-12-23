#!/usr/bin/env python3
"""Select subject, sky and background end to end: click the subject, get a selection, it becomes a local adjustment that
edits only that subject (the sky is found with no click; the background is the subject inverted) (needs a display and an engine built with AI and the model downloaded).

usage: test_subject_page.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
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
shot = sys.argv[3] if len(sys.argv) > 3 else None
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
shutil.copy(image, tmp + "/p0.jpg")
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
        ed.subject.start()
        pump(3000)                                         # the model is already downloaded: it arms at once
        assert ed.mask_view.pick is not None, "waiting for a click"
        rect = ed.mask_view._rect()
        ed.mask_view.pick, pick = None, ed.mask_view.pick
        pick(0.5, 0.35)                                    # the mountain
        pump(15000)
        adj = ed.local_panel.adjustments
        assert len(adj) == 1 and adj[0].kind == "raster" and adj[0].shape["matte"], adj
        adj[0].values["exposure.exposure"] = 1.5
        ed._local_changed()
        pump(4000)
        ed.local_panel.refresh()
        if shot:
            subprocess.run(["import", "-window", "root", shot], check=False)
        # the sky is found from the picture, with no click
        ed.subject.start("sky")
        pump(15000)
        adj = ed.local_panel.adjustments
        assert len(adj) == 2 and adj[1].kind == "raster" and not adj[1].invert, adj
        # the background: click the subject, and the adjustment is that outline inverted
        ed.subject.start("background")
        pump(3000)
        assert ed.mask_view.pick is not None, "waiting for a click on the subject"
        ed.mask_view.pick, pick = None, ed.mask_view.pick
        pick(0.5, 0.35)
        pump(15000)
        adj = ed.local_panel.adjustments
        assert len(adj) == 3 and adj[2].invert, adj
        key = next(k for k in ed._mattes if k[1] == adj[2].shape["matte"] and k[2])
        assert ed._mattes[key] is not None, "the selection is drawn on the photo"
        print("subject page ok; subject, sky and background inverted")
        self.quit()


App().run([])

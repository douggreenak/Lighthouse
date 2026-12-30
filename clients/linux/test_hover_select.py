#!/usr/bin/env python3
"""Select subject shows what a click would take as the pointer rests on things (needs a display, the engine and the
selection models; skipped otherwise). SHOT=file.png keeps a picture of the screen with the outline on it.

usage: test_hover_select.py ENGINE_BINARY some_image_with_a_thing_in_it.jpg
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
from gi.repository import Adw, GLib  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/thing.jpg")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
models = eng.call("list_ai_models").result(60)
if models.is_error or not any(m["task"] == "mask" and m["status"] == "downloaded" for m in models.json):
    print("hover select skipped: this engine has no AI support or the models are not here", flush=True)
    os._exit(0)


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not (until and until()):
        ctx.iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            self._run()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)
        os._exit(0)

    def _run(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(8000, lambda: w.store.get_n_items() == 1)
        w.open_editor(w.store.get_item(0))
        pump(10000, lambda: w.editor is not None and not w.editor._loading)
        ed = w.editor
        pump(1000)
        said = []
        ed.subject.toast = lambda m: said.append(m)
        ed.mask_btn.set_active(True)
        pump(500)
        ed.subject.start("subject")
        view = ed.mask_view
        pump(60000, lambda: said or view.pick is not None)
        assert view.pick is not None and view.hover is not None, said
        view.hover((0.517, 0.49))                 # the middle flower of Coneflowers.jpg
        pump(120000, lambda: view.outline is not None)
        assert view.outline and len(view.outline) >= 3, "an outline of the flower"
        xs = [n[0] for n in view.outline]
        assert min(xs) < 0.517 < max(xs) and max(xs) - min(xs) < 0.5, (min(xs), max(xs))
        pump(1000)
        if os.environ.get("SHOT"):
            subprocess.run(["import", "-window", "root", os.environ["SHOT"]], check=True)
        view.hover(None)
        assert view.outline is None, "off the photo, nothing is outlined"
        assert ed.subject.cancel() and view.hover is None
        print("hover select ok", flush=True)


App(application_id="org.lighthouse.TestHoverSelect").run(None)

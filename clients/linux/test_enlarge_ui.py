#!/usr/bin/env python3
"""The Super Resolution window: makes a photo of twice the size and says so. Skipped without AI support or the model.

usage: test_enlarge_ui.py ENGINE_BINARY some_image.jpg
"""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
surf = cairo.ImageSurface(cairo.FORMAT_RGB24, 320, 240)
d = cairo.Context(surf)
d.set_source_rgb(0.3, 0.5, 0.7)
d.paint()
surf.write_to_png(tmp + "/photos/small.png")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
models = eng.call("list_ai_models").result(60)
if models.is_error or not any(m["id"] == "upscale-realplksr" and m["status"] == "downloaded" for m in models.json):
    print("enlarge ui skipped: this engine has no AI support or the model is not here", flush=True)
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
        said = []
        show = w._show_toast
        w._show_toast = lambda t: (said.append(t.get_title()), show(t))
        w.activate_action("win.ai-enlarge", None)
        pump(10000, lambda: w.get_visible_dialog() is not None)
        dlg = w.get_visible_dialog()
        assert dlg.get_heading() == "Super Resolution", dlg
        dlg.emit("response", "go")
        dlg.force_close()
        pump(120000, lambda: "The enlarged photo is ready" in said or w._denoising is None and said)
        assert "The enlarged photo is ready" in said, said
        print("enlarge ui ok", flush=True)


App(application_id="org.lighthouse.TestEnlarge").run(None)

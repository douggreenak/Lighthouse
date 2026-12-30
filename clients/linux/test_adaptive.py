#!/usr/bin/env python3
"""The adaptive presets: listed above the saved ones, and "Deeper sky" adds a sky mask carrying its sliders
(needs a display, the engine and the sky model).

usage: test_adaptive.py ENGINE_BINARY some_image_with_sky.jpg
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

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
models = eng.call("list_ai_models").result(60)
if models.is_error or not any(m["task"] == "mask" and m["status"] == "downloaded" for m in models.json):
    print("adaptive skipped: this engine has no AI support or the models are not here", flush=True)
    os._exit(0)


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not (until and until()):
        ctx.iteration(False)


def labels(widget):
    if isinstance(widget, Gtk.Label):
        yield widget.get_text()
    child = widget.get_first_child()
    while child:
        yield from labels(child)
        child = child.get_next_sibling()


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
        photo = w.store.get_item(0)
        w.open_editor(photo)
        pump(10000, lambda: w.editor is not None and not w.editor._loading)
        ed = w.editor
        pump(1000)
        ed.preset_btn.popup()
        pump(10000, lambda: "Deeper sky" in list(labels(ed.preset_box)))
        assert list(labels(ed.preset_box))[:2] == ["Adaptive", "Blur background"], list(labels(ed.preset_box))[:6]
        from lighthouse_gtk import local
        sky = next(a for a in local.ADAPTIVE if a[0] == "Deeper sky")
        said = []
        ed.subject.toast = lambda m: said.append(m)
        ed._apply_adaptive(sky[1], sky[2])
        pump(120000, lambda: said or any(not a.removed for a in ed.local_panel.adjustments))
        made = [a for a in ed.local_panel.adjustments if not a.removed]
        assert len(made) == 1 and made[0].values["exposure.exposure"] == -0.4, (made, said)
        assert ed.mask_btn.get_active(), "the mask is shown, to be changed"
        pump(4000)
        history = eng.call("get_history", imgid=photo.imgid).result(60).json
        assert any(e["operation"] == "exposure" and e.get("multi_priority") for e in history), history
        ed.undo()
        assert not [a for a in ed.local_panel.adjustments if not a.removed], "one undo takes it away"
        print("adaptive ok", flush=True)


App(application_id="org.lighthouse.TestAdaptive").run(None)

#!/usr/bin/env python3
"""Depth blur: clicking what should stay sharp gives two masks, the farther one blurring more, and one undo takes both
away (needs a display, the engine and the depth model, downloaded when DOWNLOAD=1; skipped otherwise).

usage: test_depth_blur.py ENGINE_BINARY some_image_with_near_and_far.jpg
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
from gi.repository import Adw, GLib  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/near_and_far.jpg")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(60).json[0]["imgid"]
ready = eng.call("segment", imgid=imgid, target="depth", prepare=True).result(60)
if ready.is_error or (not ready.json["ready"] and os.environ.get("DOWNLOAD") != "1"):
    print("depth blur skipped: this engine has no AI support or the model is not here", flush=True)
    os._exit(0)
if not ready.json["ready"]:
    got = eng.call("download_ai_model", model="lighthouse-depth").result(1800)
    assert not got.is_error, got.text
without = eng.call("segment", imgid=imgid, target="depth").result(60)
assert without.is_error and "point" in without.text, without.text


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
        preset = next(a for a in local.ADAPTIVE if a[0] == "Depth blur")
        said = []
        ed.subject.toast = lambda m: said.append(m)
        ed._apply_adaptive(preset[1], preset[2])
        pump(60000, lambda: said or ed.mask_view.pick is not None)
        assert ed.mask_view.pick is not None, said
        ed.mask_view.pick(0.517, 0.49)           # the middle flower of Coneflowers.jpg
        pump(120000, lambda: said or len([a for a in ed.local_panel.adjustments if not a.removed]) == 2)
        made = [a for a in ed.local_panel.adjustments if not a.removed]
        assert [a.values["blurs.radius"] for a in made] == [10, 30], (made, said)
        assert len({a.shape["matte"] for a in made}) == 2, "a mask of its own each"
        pump(4000)
        history = eng.call("get_history", imgid=imgid).result(60).json
        assert len({e.get("multi_priority") for e in history if e["operation"] == "blurs"}) == 2, history
        ed.undo()
        assert not [a for a in ed.local_panel.adjustments if not a.removed], "one undo takes both away"
        print("depth blur ok", flush=True)


App(application_id="org.lighthouse.TestDepthBlur").run(None)

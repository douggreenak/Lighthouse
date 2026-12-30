#!/usr/bin/env python3
"""The Perspective menu of the crop tool: it sets all three geometry sliders as one undo step, and the saved edit keeps
them (needs a display + engine).

usage: test_perspective_ui.py ENGINE_BINARY
"""
import os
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
from lighthouse_gtk.engine import Engine  # noqa: E402
from test_auto_perspective import save_facade  # noqa: E402

os.makedirs(tmp + "/photos")
save_facade(tmp + "/photos/wall.jpg")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)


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
        photo = w.store.get_item(0)
        w.open_editor(photo)
        pump(10000, lambda: w.editor is not None and not w.editor._loading)
        ed = w.editor
        ed.crop_btn.set_active(True)
        pump(1000)
        steps = len(ed._undo)
        ed.perspective_items[0].emit("clicked")
        pump(30000, lambda: ed.values["ashift.lensshift_v"] != 0)
        v = ed.values["ashift.lensshift_v"]
        assert 20 < v < 60, v
        assert len(ed._undo) == steps + 1, "one undo step"
        pump(3000)
        saved = {e["operation"]: e for e in eng.call("get_history", imgid=photo.imgid).result(60).json}
        fields = saved["ashift"]["fields"]
        assert abs(fields["lensshift_v"] - v / 100) < 0.01, fields
        assert fields["cl"] > 0.01 and fields["cr"] < 0.99, "the empty corners are cropped away: %s" % fields
        ed.undo()
        assert ed.values["ashift.lensshift_v"] == 0
        ed.redo()
        assert ed.values["ashift.lensshift_v"] == v
        ed.perspective_items[2].emit("clicked")
        assert ed.values["ashift.lensshift_v"] == 0 and ed.values["ashift.rotation"] == 0
        print("perspective ui ok", flush=True)


App(application_id="org.lighthouse.TestPerspective").run(None)

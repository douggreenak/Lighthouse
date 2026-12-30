#!/usr/bin/env python3
"""The Find dust button: it adds heal spots for the specks in the sky as one undo step (needs a display + engine).

usage: test_dust_ui.py ENGINE_BINARY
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
from test_find_dust import DUST, save_sky  # noqa: E402

os.makedirs(tmp + "/photos")
save_sky(tmp + "/photos/sky.png")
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
        pump(1000)
        steps = len(ed._undo)
        ed.spot_panel.find.emit("clicked")
        pump(30000, lambda: ed.spot_panel.spots.spots)
        assert len(ed.spot_panel.spots.spots) == len(DUST), ed.spot_panel.spots.spots
        assert len(ed._undo) == steps + 1 and "4 dust spots" in ed.status.get_text(), ed.status.get_text()
        pump(3000)
        saved = {e["operation"] for e in eng.call("get_history", imgid=photo.imgid).result(60).json}
        assert "retouch" in saved, saved
        ed.spot_panel.find.emit("clicked")
        pump(30000, lambda: "No dust" in ed.status.get_text())
        assert len(ed.spot_panel.spots.spots) == len(DUST), ("nothing added twice", ed.status.get_text(), ed.spot_panel.spots.spots)
        ed.undo()
        assert not ed.spot_panel.spots.spots, "one undo takes them all away"
        print("dust ui ok", flush=True)


App(application_id="org.lighthouse.TestDust").run(None)

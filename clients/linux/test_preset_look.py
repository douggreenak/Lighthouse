#!/usr/bin/env python3
"""Resting on a preset shows its look, leaving goes back, and nothing is applied (needs a display + engine).

usage: test_preset_look.py ENGINE_BINARY IMAGE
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

from lighthouse_gtk import app as A, filters  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp()
for n in ("a.jpg", "b.jpg"):
    shutil.copy(sys.argv[2], os.path.join(tmp, n))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result(120)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


def until(cond, what):
    for _ in range(600):
        if cond():
            return
        pump(50)
    raise AssertionError(what)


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
        w.present()
        pump(2000)
        first = min((w.store.get_item(i) for i in range(w.store.get_n_items())), key=filters.strip_key)
        w.open_editor(first)
        pump(2500)
        ed = w.editor
        ed._load_presets()
        until(lambda: ed._presets and ed._last_png, "the presets")
        sepia, faded = (next(p for p in ed._presets if p.title == t) for t in ("Sepia", "Faded"))
        edits = eng.call("get_history", imgid=first.imgid).result(60).text
        ed._try_preset(faded)
        ed._try_preset(sepia)
        until(lambda: ed._try_png, "the look")
        assert ed._trying is sepia and ed._try_png != ed._last_png and not ed.region_view.get_visible()
        ed._try_preset(faded)
        pump(200)               # under way
        ed._try_preset(sepia)
        ed._try_preset(None)
        until(lambda: ed._try_png is None, "back")
        pump(1000)
        assert ed._try_png is None and ed.region_view.get_visible(), "a late picture does not come back"
        assert eng.call("get_history", imgid=first.imgid).result(60).text == edits, "nothing was applied"
        ed._try_preset(sepia)
        until(lambda: ed._try_png, "the look again")
        was = ed._last_png
        ed._apply_preset(sepia)
        until(lambda: ed._last_png != was and ed._try_png is None, "applied")
        print("preset look ok", flush=True)
        eng.close()
        os._exit(0)


App(application_id="test.presetlook").run([])

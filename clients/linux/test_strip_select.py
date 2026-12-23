#!/usr/bin/env python3
"""The editor's filmstrip: a plain click opens a photo, Ctrl or Shift click leaves it open, and the selection merges to HDR
(needs a display and an engine).

usage: test_strip_select.py ENGINE_BINARY IMAGE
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

from lighthouse_gtk import app as A, filters  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
for n in range(3):
    shutil.copy(image, tmp + "/p%d.jpg" % n)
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
        w.open_editor(min((w.store.get_item(i) for i in range(3)), key=filters.strip_key))
        pump(5000)
        from gi.repository import Gdk
        ed = w.editor
        photo0 = w.store.get_item(0)

        class G:
            def __init__(self, state):
                self.state = state

            def get_current_event_state(self):
                return self.state

            def set_state(self, _s):
                pass

        def at(i):
            c = w.store.get_item(i)
            # the middle of cell i in the grid
            for y in range(5, w.grid.get_height(), 10):
                for x in range(5, w.grid.get_width(), 10):
                    if w._photo_at(x, y)[0] == i:
                        return x, y
            raise AssertionError("cell %d not found" % i)

        def picked():
            return [i for i in range(w.store.get_n_items()) if w.selection.is_selected(i)]
        w._mark_in_strip(photo0)
        pump(500)
        assert picked() == [0], picked()
        w.selection.select_item(1, False)       # what Ctrl+click does in the grid
        w.selection.select_item(2, False)
        assert picked() == [0, 1, 2], picked()
        # a plain click opens a photo, a Ctrl or Shift click does not
        class Click(G):
            pass
        x, y = at(2)
        w._on_strip_click(G(Gdk.ModifierType.CONTROL_MASK), 1, *w.grid.translate_coordinates(w.scroll, x, y))
        assert w.editor.photo is photo0
        w._on_strip_click(G(0), 1, *w.grid.translate_coordinates(w.scroll, x, y))
        assert w.editor.photo is w.store.get_item(2), "a plain click opens the photo"
        w.selection.unselect_all()
        w.selection.select_range(0, 3, True)
        assert picked() == [0, 1, 2], picked()
        w.merge_selected("hdr")          # needs the engine's lighthouse-merge; three identical photos still merge
        pump(500)
        dialog = w.get_visible_dialog()
        assert dialog is not None and type(dialog).__name__ == "MergeDialog", dialog
        dialog._go(None)                 # the settings window: Merge
        pump(15000)
        assert any(p.path.endswith("-HDR.jpg") for p in (w.store.get_item(i) for i in range(w.store.get_n_items()))), "no merged photo"
        merged = [w.store.get_item(i) for i in range(w.store.get_n_items()) if w.store.get_item(i).path.endswith("-HDR.jpg")][0]
        assert os.sep + "merged" + os.sep in merged.path, merged.path
        w.open_editor(merged)
        pump(3000)
        assert w.editor.merge_btn.get_visible(), "a merged photo has its settings behind a button"
        print("strip select ok")
        self.quit()


App().run([])

#!/usr/bin/env python3
"""The folder menu: nested folders are indented, and rename on disk and delete work from their dialogs
(needs a display + engine).

usage: test_folder_ui.py ENGINE_BINARY IMAGE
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
os.environ["XDG_DATA_HOME"] = tmp + "/trash-home"       # its own trash, nothing lands in the real one
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

trip = tmp + "/Trip"
os.makedirs(trip + "/Day 1")
shutil.copy(sys.argv[2], trip + "/a.jpg")
shutil.copy(sys.argv[2], trip + "/Day 1/b.jpg")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=trip).result(120)
eng.call("import_images", folder=trip + "/Day 1").result(120)


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not (until and until()):
        ctx.iteration(False)


def find(widget, kind):
    if isinstance(widget, kind):
        yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from find(child, kind)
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
        pump(8000, lambda: len(w.rolls) == 2)
        top, day = w.rolls
        assert w.roll_list.get_row_at_index(1).get_margin_start() == 0
        assert w.roll_list.get_row_at_index(2).get_margin_start() > 0, "the folder inside is indented"

        w.rename_roll(top)
        pump(500)
        dlg = w.get_visible_dialog()
        entry, check = next(find(dlg, Gtk.Entry)), next(find(dlg, Gtk.CheckButton))
        check.set_active(True)
        assert entry.get_text() == "Trip", entry.get_text()
        entry.set_text("Iceland")
        dlg.emit("response", "rename")
        dlg.force_close()
        pump(10000, lambda: w.rolls and w.rolls[0]["folder"].endswith("Iceland"))
        assert os.path.isfile(tmp + "/Iceland/Day 1/b.jpg") and not os.path.exists(trip), w.rolls

        w.delete_roll(w.rolls[1])
        pump(500)
        dlg = w.get_visible_dialog()
        dlg.emit("response", "delete")
        dlg.force_close()
        pump(10000, lambda: len(w.rolls) == 1)
        assert len(w.rolls) == 1 and not os.path.exists(tmp + "/Iceland/Day 1"), w.rolls
        assert os.path.isfile(tmp + "/Iceland/a.jpg")
        print("folder ui ok", flush=True)


App(application_id="org.lighthouse.TestFolders").run(None)

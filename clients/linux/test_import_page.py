#!/usr/bin/env python3
"""The Import button asks for a folder or individual pictures; both bring photos in, with the label showing progress
(needs a display).

usage: test_import_page.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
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

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
os.makedirs(tmp + "/in/sub")
for n in range(12):
    shutil.copy(image, "%s/in/%s/p%02d.jpg" % (tmp, "sub" if n % 2 else ".", n))
eng = Engine(tmp + "/cfg", binary)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


def widgets(root):
    child = root.get_first_child()
    while child:
        yield child
        yield from widgets(child)
        child = child.get_next_sibling()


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
        pump(1500)
        w._on_import(None)                              # the question comes first
        pump(500)
        dlg = [x for x in Gtk.Window.list_toplevels() if x is not w] or None
        labels = [x.get_label() for x in widgets(w) if isinstance(x, Gtk.CheckButton)]
        assert any("folder of pictures" in (l or "") for l in labels) and any("Individual" in (l or "") for l in labels), \
            ("the choice is shown", labels)
        # individual pictures
        w.import_paths([tmp + "/in/p00.jpg", tmp + "/in/sub/p01.jpg"])
        pump(4000)
        assert w.store.get_n_items() == 2, w.store.get_n_items()
        # a folder, subfolders included
        w.import_folder(tmp + "/in")
        pump(6000)
        assert w.store.get_n_items() == 12, w.store.get_n_items()
        assert "Importing" not in w.count_label.get_text(), w.count_label.get_text()
        print("import page ok")
        sys.stdout.flush()
        os._exit(0)


App(application_id="org.lighthouse.test.import").run([])

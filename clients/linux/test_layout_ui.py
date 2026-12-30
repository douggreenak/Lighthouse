#!/usr/bin/env python3
"""The Print layouts and Web gallery windows: their choices reach the engine and the files appear.

usage: test_layout_ui.py ENGINE_BINARY PHOTO.jpg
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
shutil.copy(sys.argv[2], tmp + "/photos/one.jpg")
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
        Gtk.FileLauncher.launch = lambda *_a: None          # nothing opens outside the test
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(8000, lambda: w.store.get_n_items() == 1)
        for action, tool, out, result in (("print-layouts", "make_pages", tmp + "/p.pdf", tmp + "/p.pdf"),
                                          ("web-gallery", "make_gallery", tmp + "/site", tmp + "/site/index.html")):
            w.activate_action("win." + action, None)
            pump(3000, lambda: w.get_visible_dialog() is not None)
            d = w.get_visible_dialog()
            pump(500)
            d.make(tool, d.args(out), result)
            pump(120000, lambda: os.path.exists(result))
            assert os.path.exists(result), action
            pump(1500)
        print("layout ui ok", flush=True)


App(application_id="org.lighthouse.TestLayout").run(None)

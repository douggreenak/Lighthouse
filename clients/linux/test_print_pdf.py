#!/usr/bin/env python3
"""Printing a photo (to a PDF here): the engine develops it and GTK lays it on the page (needs a display + engine) (needs a display + engine).

usage: test_mask_overlay.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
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

from lighthouse_gtk import app as A, local_overlay as geo  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
shot = sys.argv[3] if len(sys.argv) > 3 else None
tmp = tempfile.mkdtemp()
shutil.copy(image, tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(Adw.Application):
    passed = False

    def do_activate(self):
        try:
            self.scenario()
            self.passed = True
        finally:        # a failed assertion must end the app and fail the test, not leave it running or exit 0
            self.quit()

    def scenario(self):
        from lighthouse_gtk.print_photo import print_photo
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2500)
        out = os.environ.get("PRINT_PDF") or tmp + "/print.pdf"
        msgs = []
        print_photo(w, w.store.get_item(0), action=Gtk.PrintOperationAction.EXPORT, pdf_path=out, done=msgs.append)
        pump(15000)
        assert os.path.isfile(out) and open(out, "rb").read(5) == b"%PDF-", (out, msgs)
        assert os.path.getsize(out) > 20000, "the photo is on the page: %d bytes" % os.path.getsize(out)
        assert not [f for f in os.listdir(__import__("tempfile").gettempdir()) if f.startswith("lighthouse-print-")], "the temporary file is removed"
        print("print ok", os.path.getsize(out), msgs)


app = App()
app.run([])
sys.exit(0 if app.passed else 1)

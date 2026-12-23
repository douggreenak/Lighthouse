#!/usr/bin/env python3
"""A photo stored rotated by its EXIF orientation (a portrait shot on a landscape sensor) keeps its shape when zoomed
(needs a display + engine).

usage: test_zoom_portrait.py ENGINE_BINARY LANDSCAPE_IMAGE
"""
import os
import struct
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

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
data = open(sys.argv[2], "rb").read()
tiff = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 1) + struct.pack("<HHIHH", 0x0112, 3, 1, 6, 0) + struct.pack("<I", 0)
app1 = b"Exif\x00\x00" + tiff
open(tmp + "/portrait.jpg", "wb").write(data[:2] + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + data[2:])
eng = Engine(tmp + "/cfg", sys.argv[1])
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
        w.present()
        pump(2000)
        w.open_editor(w.store.get_item(0))
        pump(3000)
        ed = w.editor
        pt = ed.picture.get_paintable()
        shown = pt.get_intrinsic_width() / pt.get_intrinsic_height()
        assert shown < 1, ("the test photo is shown upright (portrait)", shown)
        for _ in range(4):
            ed.zoom_by(1, 100, 100)
        pump(3000)
        assert ed.zoomed
        rw, rh = ed.picture.get_size_request()
        pt = ed.picture.get_paintable()
        want = pt.get_intrinsic_width() / pt.get_intrinsic_height()
        assert abs(rw / rh - want) / want < 0.01, "zoomed shape %dx%d (%.3f) against the photo's %.3f" % (rw, rh, rw / rh, want)
        # a landscape photo, uncropped and cropped: the same, only subtler
        ed.set_zoom(False)
        pump(500)
        for _ in range(4):
            ed.zoom_by(1, 100, 100)
        pump(2500)
        rw, rh = ed.picture.get_size_request()
        pt = ed.picture.get_paintable()
        want = pt.get_intrinsic_width() / pt.get_intrinsic_height()
        assert abs(rw / rh - want) / want < 0.002, ("zoomed shape", rw, rh, want)
        assert ed.picture.get_content_fit() == Gtk.ContentFit.CONTAIN, "a picture box is never filled"
        print("zoom portrait ok")
        sys.stdout.flush()
        os._exit(0)


App(application_id="org.lighthouse.test.zoomportrait").run([])

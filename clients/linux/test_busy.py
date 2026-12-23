#!/usr/bin/env python3
"""The header spinner runs while slow work does, and stays until the last job is done (needs a display and an engine).

usage: test_busy.py ENGINE_BINARY IMAGE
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

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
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
    def do_activate(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(1500)
        assert not w.busy_spinner.get_visible(), "idle window shows no spinner"
        w.busy_begin()
        w.busy_begin()
        assert w.busy_spinner.get_visible()
        w.busy_end()
        assert w.busy_spinner.get_visible(), "one job is still running"
        w.busy_end()
        assert not w.busy_spinner.get_visible()
        w.busy_end()
        assert not w.busy_spinner.get_visible(), "an extra end does not break the count"
        fut = w.busy_for(eng.call("check_library"))
        assert w.busy_spinner.get_visible()
        fut.result(60)
        pump(500)
        assert not w.busy_spinner.get_visible(), "the spinner stops when the request is answered"
        w.check_library()          # the real action: spins and answers
        pump(200)
        pump(2500)
        assert not w.busy_spinner.get_visible()
        print("busy spinner ok")
        self.quit()


App().run([])

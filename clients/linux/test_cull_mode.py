#!/usr/bin/env python3
"""Cull mode in a real window: decided photos leave the list and the editor moves on (needs a display + engine).

usage: test_cull_mode.py ENGINE_BINARY IMAGE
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
from lighthouse_gtk.culling import action_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp()
for n in ("a.jpg", "b.jpg", "c.jpg"):
    shutil.copy(sys.argv[2], os.path.join(tmp, n))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result(120)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(Adw.Application):
    def do_activate(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2000)
        assert w.store.get_n_items() == 3
        w._set_filter(unrated=True)
        pump(1500)
        assert w.store.get_n_items() == 3, "nothing decided yet"
        # the left end of the filmstrip (by date taken), so that there is always a next photo to move on to
        first = min((w.store.get_item(i) for i in range(3)), key=filters.strip_key)
        w.open_editor(first)
        pump(1500)
        w.cull([first], action_for("4"))                    # rate it: it leaves the list, the editor moves on
        pump(500)
        assert w.store.get_n_items() == 2, w.store.get_n_items()
        assert w.editor is not None and w.editor.photo is not first, "the editor moved to the next photo"
        second = w.editor.photo
        w.cull([second], action_for("x"))                    # reject the next
        pump(500)
        assert w.store.get_n_items() == 1 and w.editor.photo is not second
        w.cull([w.editor.photo], action_for("0"))            # zero stars is no decision: it stays
        pump(500)
        assert w.store.get_n_items() == 1
        w.cull([w.editor.photo], action_for("3"))
        pump(500)
        assert w.store.get_n_items() == 0 and w.editor is None, "nothing left closes the editor"
        print("cull mode ok")
        self.quit()


App().run([])

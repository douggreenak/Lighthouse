#!/usr/bin/env python3
"""One section at a time, hidden sections, and the second-screen window.

usage: test_workspace.py ENGINE_BINARY PHOTO.jpg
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

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A, prefs  # noqa: E402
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
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(8000, lambda: w.store.get_n_items() == 1)
        w.open_editor(w.store.get_item(0))
        pump(3000)
        sections = w.editor._expanders
        first, second = list(sections)[:2]
        w.editor.set_solo(True, first)
        sections[second].set_expanded(True)
        assert [k for k, e in sections.items() if e.get_expanded()] == [second], "one at a time"
        w.editor.hide_section(second)
        assert not sections[second].get_visible() and prefs.get("hidden_sections") == [second]
        w.editor.show_sections()
        assert sections[second].get_visible() and prefs.get("hidden_sections") == []
        w.activate_action("win.second-screen", None)
        pump(60000, lambda: w._second.picture.get_paintable() is not None)
        assert w._second.picture.get_paintable() is not None
        shown = w._second.shown
        eng.call("render", input={"imgid": w.editor.photo.imgid}, width=64, height=64,
                 stack=[{"operation": "exposure", "params": {"exposure": 1.0}}]).result(120)
        pump(60000, lambda: w._second.shown != shown)
        assert w._second.shown != shown, "an edit reaches the second screen"
        w._second.close()
        pump(500)
        assert not w._second.timer
        print("workspace ok", flush=True)


App(application_id="org.lighthouse.TestWorkspace").run(None)

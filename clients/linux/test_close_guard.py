#!/usr/bin/env python3
"""Reset on the open photo shows in the editor (issue 346), and closing during an export asks first (issue 350)
(needs a display + engine).

usage: test_close_guard.py ENGINE_BINARY IMAGE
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
from lighthouse_gtk import app as A, export_run, projects  # noqa: E402
from lighthouse_gtk.develop import values_from_history  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
for n in range(2):
    shutil.copy(sys.argv[2], "%s/photos/p%d.jpg" % (tmp, n))


def wait(until, seconds=60):
    end = GLib.get_monotonic_time() + seconds * 1000000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not until():
        ctx.iteration(False)
    assert until(), "timed out"


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        GLib.MainContext.default().iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            self._run()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)

    def _run(self):
        eng = Engine(tmp + "/cfg", sys.argv[1])
        eng.call("import_images", folder=tmp + "/photos").result(120)
        win = A.LibraryWindow(self, eng, projects.Project(None, "Test", tmp + "/cfg"))
        win.present()
        wait(lambda: win.store.get_n_items() == 2)
        photo = win.store.get_item(0)
        win.open_editor(photo)
        wait(lambda: win.editor is not None and not win.editor._loading)
        scale = win.editor._scales["exposure.exposure"][0]
        scale.set_value(2.0)
        win.picked_photos = lambda: [photo]
        win.reset_edits()                   # before the slider's save has gone out
        wait(lambda: win._bulk == 0 and win.editor.values["exposure.exposure"] == 0.0)
        pump(1500)
        history = eng.call("get_history", imgid=photo.imgid).result(30).json
        assert values_from_history(history)["exposure.exposure"] == 0.0, "the reset stayed"

        run = export_run.ExportRun(3, tmp)
        win._exports.append(run)
        win.close()
        pump(500)
        assert win.get_visible(), "closing with an export running asks first"
        win._close_when_done = True
        win._export_finished(run)
        wait(lambda: not win.get_visible(), 10)
        print("close guard ok")
        os._exit(0)


App(application_id="org.lighthouse.TestCloseGuard").run([])

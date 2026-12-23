#!/usr/bin/env python3
"""The engine is killed while a photo is open: a new engine starts on the same project, the same photo is open again, a note
says what happened and the project's edits are all there. A crash that keeps happening ends in the error window instead of
going round for ever (needs a display + engine).

usage: test_engine_recovery.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import signal
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
base = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["LIGHTHOUSE_DATA_DIR"] = base + "/data"
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
os.environ["LIGHTHOUSE_ENGINE"] = sys.argv[1]
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A, projects  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(base + "/photos")
for n in range(3):
    shutil.copy(sys.argv[2], "%s/photos/p%d.jpg" % (base, n))
project = projects.create(base + "/Trip.lighthouse")
eng = Engine(project.configdir, sys.argv[1])
eng.call("import_images", folder=base + "/photos").result(120)
ids = [i["imgid"] for i in eng.call("list_images").result(30).json]
eng.call("set_rating", imgids=[ids[1]], rating=4).result(30)
eng.close()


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

    def libs(self):
        return [w for w in self.get_windows() if isinstance(w, A.LibraryWindow)]

    def _run(self):
        self.open_project = A.LighthouseApp.open_project.__get__(self)
        self._open_ready = A.LighthouseApp._open_ready.__get__(self)
        self.welcome = None
        self.recents = projects.Recents(base + "/recent.json")
        self.import_dir = None
        self.resume = None
        self.open_project(project)
        pump(8000, lambda: self.libs() and self.libs()[0].store.get_n_items() == 3)
        w = self.libs()[0]
        assert w.store.get_n_items() == 3
        photo = w.store.get_item(1)
        w.open_editor(photo)
        pump(3000)
        first_engine = w.engine
        for crash in range(1, 4):
            w = self.libs()[0]
            old = w.engine
            os.kill(old._proc.pid, signal.SIGSEGV if crash == 2 else signal.SIGKILL)
            pump(15000, lambda: [x for x in self.libs() if x.engine is not old] and self.libs()[0].editor is not None)
            wins = self.libs()
            assert len(wins) == 1 and wins[0].engine is not old, ("one window, a new engine", wins)
            nw = wins[0]
            assert nw.store.get_n_items() == 3 and nw.editor is not None and nw.editor.photo.path == photo.path, \
                ("the same photo is open again after crash %d" % crash)
            assert nw.engine.alive
            rated = [i for i in nw.engine.call("list_images").result(30).json if i["rating"] == 4]
            assert len(rated) == 1, "the rating made before is still there"
        # the fourth crash in a short time: no more restarts, the error window instead
        w = self.libs()[0]
        old = w.engine
        os.kill(old._proc.pid, signal.SIGKILL)
        pump(5000, lambda: w._engine_gone and w.crash_layer.get_last_child() is not None and w.crash_layer.get_last_child().has_css_class("engine-error"))
        wins = self.libs()
        assert len(wins) == 1 and wins[0] is w, "no new window after the fourth crash"
        cover = w.crash_layer.get_last_child()
        assert cover.has_css_class("engine-error") and cover.get_mapped(), "the error covers the window"
        print("engine recovery ok")
        sys.stdout.flush()
        os._exit(0)


App(application_id="org.lighthouse.test.recovery").run([])

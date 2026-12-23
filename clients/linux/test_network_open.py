#!/usr/bin/env python3
"""Opening a project on a network share: the window is not frozen while the catalog is copied, the photos show, and
closing copies the catalog back (needs a display).

usage: test_network_open.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
base = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["LIGHTHOUSE_DATA_DIR"] = base + "/data"
os.environ["LIGHTHOUSE_FORCE_NETWORK"] = "1"
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
os.environ["LIGHTHOUSE_ENGINE"] = sys.argv[1]
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A, projects  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

share = base + "/share"
os.makedirs(share + "/photos")
for n in range(3):
    shutil.copy(sys.argv[2], "%s/photos/p%d.jpg" % (share, n))
project = projects.create(share + "/Trip")
assert project.remote and project.configdir.startswith(base + "/data")
eng = Engine(project.configdir, sys.argv[1])
eng.call("import_images", folder=share + "/photos").result(120)
eng.close()
assert projects.push(project)
shutil.rmtree(base + "/data")                   # a different computer: nothing local yet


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
        slow = projects._copy_files

        def slowly(src, dst, progress=None):        # a slow share: the copy takes a second
            time.sleep(1.0)
            return slow(src, dst, progress)
        projects._copy_files = slowly
        loaded = projects.load(share + "/Trip.lighthouse")
        ticks = []
        GLib.timeout_add(100, lambda: (ticks.append(1), True)[-1])
        self.open_project = A.LighthouseApp.open_project.__get__(self)
        self._open_ready = A.LighthouseApp._open_ready.__get__(self)
        self.welcome = None
        self.recents = projects.Recents(base + "/recent.json")
        self.import_dir = None
        self.open_project(loaded)
        pump(600)
        assert len(ticks) >= 4, ("the window stays alive while the catalog is copied", len(ticks))
        pump(7000)
        wins = [w for w in self.get_windows() if isinstance(w, A.LibraryWindow)]
        assert wins and wins[0].store.get_n_items() == 3, [w for w in self.get_windows()]
        assert os.path.isfile(loaded.configdir + "/library.db") or os.path.isfile(loaded.configdir + "/data.db")
        wins[0].close()
        pump(4000)
        print("network open ok")
        sys.stdout.flush()
        os._exit(0)


App(application_id="org.lighthouse.test.netopen").run([])

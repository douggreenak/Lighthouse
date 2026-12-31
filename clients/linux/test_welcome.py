#!/usr/bin/env python3
"""The welcome screen and projects in a real window (needs a display + engine).

usage: test_welcome.py ENGINE_BINARY
"""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["LIGHTHOUSE_ENGINE"] = sys.argv[1]
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import GLib  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk import projects as P  # noqa: E402

tmp = tempfile.mkdtemp()
recents = P.Recents(os.path.join(tmp, "recent.json"))
existing = P.create(os.path.join(tmp, "Old shoot"))
recents.add(existing)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(A.LighthouseApp):
    passed = False

    def do_activate(self):
        try:
            self.scenario()
            self.passed = True
        finally:        # a failed assertion must end the app and fail the test, not leave it running or exit 0
            self.quit()

    def scenario(self):
        A.LighthouseApp._on_activate(self, self)
        pump(800)
        w = self.welcome
        assert w is not None, "no configdir and no project: the welcome screen shows"
        assert len(w._rows) == 1 and w._rows[0].get_title() == "Old shoot", [r.get_title() for r in w._rows]
        w._rows[0].emit("activated")                      # pick a recent project
        pump(2500)
        assert self.welcome is None, "the welcome closes once a project opens"
        wins = [x for x in self.get_windows() if isinstance(x, A.LibraryWindow)]
        assert len(wins) == 1 and wins[0].get_title() == "Old shoot" and wins[0].project.path == existing.path
        wins[0].close_project()                           # back to the welcome screen
        pump(2500)
        assert self.welcome is not None and not [x for x in self.get_windows() if isinstance(x, A.LibraryWindow)]
        fresh = P.create(os.path.join(tmp, "Brand new"))  # what the New project dialog does
        self.welcome.opened(fresh)
        pump(2500)
        assert [i["name"] for i in recents.items()] == ["Brand new", "Old shoot"], recents.items()
        assert os.path.isfile(os.path.join(fresh.configdir, "library.db")), "the library lives beside the project file"
        for x in self.get_windows():
            x.close()
        print("welcome ok")


A.LighthouseApp = App
app = App(recents=recents)
app.run([])
sys.exit(0 if app.passed else 1)

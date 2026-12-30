#!/usr/bin/env python3
"""The People window: finds the faces, a typed name becomes a keyword, Show lists that person's photos. Needs an
engine with AI support, the face models and FACES, a folder of portraits (see test_faces.py); skipped otherwise.

usage: test_people_ui.py ENGINE_BINARY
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

source = os.environ.get("FACES", "")
if not os.path.isdir(source):
    print("people ui skipped: no FACES folder", flush=True)
    os._exit(0)
shutil.copytree(source, tmp + "/photos")
eng = Engine(tmp + "/project", sys.argv[1])
ready = eng.call("faces", action="status").result(60)
if ready.is_error or not ready.json["ready"]:
    print("people ui skipped: no AI support or no models", flush=True)
    os._exit(0)
eng.call("import_images", folder=tmp + "/photos").result(120)


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not (until and until()):
        ctx.iteration(False)


def every(widget, kind):
    if isinstance(widget, kind):
        yield widget
    child = widget.get_first_child()
    while child:
        yield from every(child, kind)
        child = child.get_next_sibling()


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
        pump(8000, lambda: w.store.get_n_items() == 3)
        w.activate_action("win.people", None)
        pump(3000, lambda: w.get_visible_dialog() is not None)
        d = w.get_visible_dialog()
        pump(120000, lambda: d.pages.get_visible_child_name() == "list")
        assert len(d.groups) == 3, (d.said.get_text(), d.groups and len(d.groups))
        entry = next(every(d.list, Gtk.Entry))
        entry.set_text("Somebody")
        entry.emit("activate")
        pump(30000, lambda: d.groups[0]["name"] == "Somebody")
        assert d.groups[0]["name"] == "Somebody", d.groups[0]["name"]
        pump(1000)
        show = next(b for b in every(d.list, Gtk.Button) if b.get_label() == "Show")
        assert show.get_sensitive()
        show.emit("clicked")
        pump(15000, lambda: w.store.get_n_items() == 2)
        assert w.store.get_n_items() == 2, w.store.get_n_items()
        print("people ui ok", flush=True)


App(application_id="org.lighthouse.TestPeople").run(None)

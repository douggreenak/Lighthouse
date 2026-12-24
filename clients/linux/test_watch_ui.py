#!/usr/bin/env python3
"""A watched folder in the window: a new photo appears by itself, and the folder being looked at stays.

usage: test_watch_ui.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import signal
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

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


class Wheel:
    def __init__(self, mods=0):
        self.mods = Gdk.ModifierType(mods)

    def get_current_event_state(self):
        return self.mods


def snap(win, name):
    if not shot:
        return
    s = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(s, win.get_width(), win.get_height())
    from gi.repository import Graphene
    node = s.to_node()
    if node is None:
        return
    win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height())).save_to_png(shot + name + ".png")


class App(Adw.Application):
    def do_activate(self):
        try:
            self.run_checks()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)

    def run_checks(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2500)
        assert w.store.get_n_items() == 1
        w.roll_list.select_row(w.roll_list.get_row_at_index(1))       # the one folder, not "All Photos"
        pump(1000)
        roll = w.roll_list.get_selected_row().roll
        drop = tmp + "/drop"
        os.makedirs(drop)
        w.watch_folder(drop, every=1)
        shutil.copyfile(image, drop + "/b.jpg")
        pump(9000)
        assert w.roll_list.get_selected_row().roll == roll, "the place is kept"
        w.roll_list.select_row(w.roll_list.get_row_at_index(0))
        pump(1500)
        assert w.store.get_n_items() == 2, w.store.get_n_items()
        w.lookup_action("watch-folder").activate(None)
        assert w._watched is None
        print("watch ui ok")
        os._exit(0)


App(application_id="org.lighthouse.WatchTest").run([])

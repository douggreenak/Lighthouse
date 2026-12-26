#!/usr/bin/env python3
"""Reset all takes the crop and the straightening with it, with the crop tool open or shut (needs a display + engine).

usage: test_reset_crop.py ENGINE_BINARY IMAGE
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

tmp = tempfile.mkdtemp()
shutil.copy(sys.argv[2], tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result(120)
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
failed = []


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        GLib.MainContext.default().iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            win = A.LibraryWindow(self, eng)
            win.present()
            pump(3000)
            win.open_editor(win.store.get_item(0))
            pump(4000)
            ed = win.editor

            def state():
                history = eng.call("get_history", imgid=ed.photo.imgid).result(60).json
                pt = ed.picture.get_paintable()
                return (ed._crop_get(), ed.values.get("ashift.rotation", 0),
                        round(pt.get_intrinsic_width() / pt.get_intrinsic_height(), 2),
                        sorted({i["operation"] for i in history} & {"crop", "ashift"}))

            clean = state()
            for tool_open, straighten, wait in ((False, 0, 2500), (True, 0, 2500), (False, 5, 2500), (True, 5, 2500),
                                                (False, 0, 0), (True, 3, 0)):
                ed.crop_btn.set_active(True)
                pump(1500)
                ed._checkpoint()
                ed._crop_set((0.2, 0.1, 0.7, 0.9))
                if straighten:
                    ed.crop_angle.set_value(straighten)
                pump(wait)
                if not tool_open:
                    ed.crop_btn.set_active(False)
                    pump(wait)
                ed.reset_btn.emit("clicked")
                pump(4000)
                if tool_open:
                    ed.crop_btn.set_active(False)
                    pump(2500)
                now = state()
                print("tool open %s angle %s wait %s:" % (tool_open, straighten, wait), now, flush=True)
                assert now[:3] == clean[:3], (clean, now)
            print("reset crop ok", flush=True)
        except BaseException:
            import traceback
            traceback.print_exc()
            failed.append(1)
        self.quit()


App().run([])
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if failed else 0)

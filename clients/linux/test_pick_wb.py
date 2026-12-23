#!/usr/bin/env python3
"""The white balance eyedropper sets Temp and Tint, saves and undoes (needs a display + engine).

usage: test_pick_wb.py ENGINE_BINARY IMAGE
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
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, GLib, Graphene, Gtk  # noqa: E402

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
            pump(3000)
            ed = win.editor
            ed.wb_btn.set_active(True)
            pump(300)
            # a real click in the middle of the picture, through the gesture's own handler
            rx, ry, rw, rh = ed.mask_view._rect()
            ok, p = ed.mask_view.compute_point(ed._overlay_box, Graphene.Point().init(rx + rw * 0.5, ry + rh * 0.7))
            assert ok
            ed._wb_click(Gtk.GestureClick(), 1, p.x, p.y)
            pump(6000)
            assert not ed.wb_btn.get_active()
            t, tint = ed.values["channelmixerrgb.rel_temperature"], ed.values["channelmixerrgb.rel_tint"]
            assert t != 6500 or tint != 0, ed.status.get_text()
            hist = eng.call("get_history", imgid=ed.photo.imgid).result(30).json
            cc = [h for h in hist if h["operation"] == "channelmixerrgb"][-1]["fields"]
            assert abs(cc["rel_tint"] - tint) < 0.1 and abs(cc["rel_temperature"] - t) < 1, (cc, t, tint)
            ed.undo()
            pump(1500)
            assert ed.values["channelmixerrgb.rel_temperature"] == 6500 and ed.values["channelmixerrgb.rel_tint"] == 0
            print("pick ok", t, tint)
        except BaseException as e:      # noqa: BLE001 - quit instead of hanging
            failed.append(e)
            raise
        finally:
            self.quit()


App(application_id="io.github.douggreenak.Lighthouse.PickWbTest").run([])
eng.close()
sys.exit(1 if failed else 0)

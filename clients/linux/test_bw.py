#!/usr/bin/env python3
"""The B&W button takes the color out and puts it back (needs a display + engine).

usage: test_bw.py ENGINE_BINARY IMAGE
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
            pump(3000)
            ed = win.editor
            key = "colorbalancergb.saturation_global"
            ed.toggle_bw()
            pump(2000)
            assert ed.values[key] == -100, ed.values[key]
            hist = eng.call("get_history", imgid=ed.photo.imgid).result(30).json
            assert any(h["operation"] == "colorbalancergb" and abs(h["fields"]["saturation_global"] + 1) < 1e-4 for h in hist), hist
            ed.toggle_bw()
            pump(500)
            assert ed.values[key] == 0 and not ed.bw_btn.get_active()
            pump(1000)                  # changes closer together are one step
            ed.bw_btn.set_active(True)
            pump(1000)
            assert ed.values[key] == -100
            ed.undo()
            assert ed.values[key] == 0 and not ed.bw_btn.get_active(), "the button follows undo"
            # a curve edit is an undo step as well, saved or not, and shows as a dot on its tool
            steps = len(ed._undo)
            curve, dot = ed.curve_panel, ed.tool_btns["Tone curve"]._dot
            ed.tool_btns["Tone curve"].set_active(True)
            pump(1000)
            w, h = curve.area.get_width(), curve.area.get_height()
            curve._begin(None, w * 0.5, h * 0.3)
            for i in range(5):
                curve._update(None, 0, -i)
            curve._grab = None
            made = [list(n) for n in curve.nodes]
            assert len(ed._undo) == steps + 1 and dot.get_visible(), "one drag, one step"
            pump(2500)
            ed.undo()
            assert curve.nodes == [[0, 0], [1, 1]] and not dot.get_visible(), curve.nodes
            pump(2500)
            hist = eng.call("get_history", imgid=ed.photo.imgid).result(30).json
            assert not any(m["operation"] == "rgbcurve" and m.get("enabled") for m in hist), "undone, but saved"
            ed.redo()
            assert curve.nodes == made and dot.get_visible(), curve.nodes
            print("bw ok")
        except BaseException as e:      # noqa: BLE001 - quit instead of hanging
            failed.append(e)
            raise
        finally:
            self.quit()


App(application_id="io.github.douggreenak.Lighthouse.BwTest").run([])
eng.close()
sys.exit(1 if failed else 0)

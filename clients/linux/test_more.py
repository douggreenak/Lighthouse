#!/usr/bin/env python3
"""Rotate, Previous, Sync, section reset, crop keys, Home/End, lights out, auto advance, export again (needs a display + engine).

usage: test_more.py ENGINE_BINARY IMAGE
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
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp()
os.mkdir(tmp + "/p")
for n in "abc":
    shutil.copy(sys.argv[2], tmp + "/p/%s.jpg" % n)
os.environ.setdefault("XDG_CONFIG_HOME", tmp + "/conf")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/p").result(120)
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
failed = []


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        GLib.MainContext.default().iteration(False)


def history(imgid, op):
    h = [x for x in eng.call("get_history", imgid=imgid).result(60).json if x["operation"] == op and x["enabled"]]
    return h[-1]["fields"] if h else None


class App(Adw.Application):
    def do_activate(self):
        try:
            win = A.LibraryWindow(self, eng)
            win.present()
            pump(3000)
            items = [win.store.get_item(i) for i in range(win.store.get_n_items())]
            ids = [p.imgid for p in items]
            win.open_editor(items[0])
            pump(3000)
            items = [win.store.get_item(i) for i in range(win.store.get_n_items())]     # the filmstrip has its own order
            ids = [p.imgid for p in items]
            win.open_editor(items[0])
            pump(3000)
            ed = win.editor

            def key(val, state=0):
                win.editor._on_key(None, val, 0, Gdk.ModifierType(state))
                pump(400)

            ctrl, shift, alt = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK, Gdk.ModifierType.ALT_MASK
            key(Gdk.KEY_bracketright, ctrl)
            pump(3000)
            assert history(ids[0], "flip")["orientation"] not in (None, "ORIENTATION_NONE"), history(ids[0], "flip")
            key(Gdk.KEY_bracketleft, ctrl)
            pump(3000)

            ed = win.editor
            ed._scales["exposure.exposure"][0].set_value(1.0)
            ed._scales["colorbalancergb.contrast"][0].set_value(30)
            pump(2000)
            key(Gdk.KEY_End)
            pump(2500)
            assert win.editor.photo.imgid == ids[-1]
            key(Gdk.KEY_v, ctrl | alt)          # Previous: the first photo's settings onto this one
            pump(5000)
            assert abs(history(ids[-1], "exposure")["exposure"] - history(ids[0], "exposure")["exposure"]) < 1e-4
            assert abs(win.editor.values["exposure.exposure"] - 1.0) < 1e-3, win.editor.values["exposure.exposure"]

            key(Gdk.KEY_Home)
            pump(2500)
            assert win.editor.photo.imgid == ids[0]
            for i in range(3):
                win.selection.select_item(i, False)
            key(Gdk.KEY_s, ctrl | shift)        # Sync onto the selection
            pump(5000)
            assert abs(history(ids[1], "exposure")["exposure"] - history(ids[0], "exposure")["exposure"]) < 1e-4

            ed = win.editor
            sec = next(s for s in A.SECTIONS if s.id == "basic")
            ed.reset_section(sec)
            pump(2000)
            assert ed.values["exposure.exposure"] == 0 and ed.values["colorbalancergb.contrast"] == 0

            key(Gdk.KEY_r)
            pump(3000)
            assert ed.cropping
            first = ed.crop_view.guide
            key(Gdk.KEY_o)
            assert ed.crop_view.guide != first
            wide = ed.crop_size.get_text()
            key(Gdk.KEY_x)
            turned = ed.crop_size.get_text()
            w, h = (int(v) for v in turned.split(" \u00d7 "))
            assert wide != turned and h > w, (wide, turned)
            shot = os.environ.get("SHOT")
            if shot:
                pump(1500)
                p = Gtk.WidgetPaintable(widget=win)
                snap = Gtk.Snapshot()
                p.snapshot(snap, win.get_width(), win.get_height())
                win.get_native().get_renderer().render_texture(snap.to_node(), None).save_to_png(shot)
            key(Gdk.KEY_Return)

            ed.clip_btn.set_active(False)
            assert ed.hist_area.observe_controllers().get_n_items() >= 1

            key(Gdk.KEY_l)
            pump(2500)
            lights = [w for w in Gtk.Window.list_toplevels() if w.get_title() == "Lights out" and w.get_visible()]
            assert lights and lights[0].picture.get_paintable() is not None
            lights[0]._key(None, Gdk.KEY_Escape, 0, 0)
            pump(500)

            win.lookup_action("auto-advance").activate(None)
            pump(300)
            before = win.editor.photo.imgid
            key(Gdk.KEY_3)
            pump(2500)
            assert win.editor.photo.imgid == ids[ids.index(before) + 1], "auto advance"
            win.lookup_action("auto-advance").activate(None)

            from lighthouse_gtk import prefs
            prefs.put("export", {"folder": tmp + "/out", "format": "jpeg", "quality": 80, "size": 1080})
            key(Gdk.KEY_e, ctrl | shift)
            pump(8000)
            assert os.listdir(tmp + "/out"), "export again wrote nothing"
            win.close_editor()
            pump(1500)
            win.selection.select_all()
            dlg = win.ask_rename()
            pump(800)
            dlg.get_extra_child().set_text("trip_{seq}")
            dlg.emit("response", "ok")
            dlg.force_close()
            pump(4000)
            names = sorted(os.path.basename(win.store.get_item(i).path) for i in range(win.store.get_n_items()))
            assert names == ["trip_0001.jpg", "trip_0002.jpg", "trip_0003.jpg"], names
            assert sorted(n for n in os.listdir(tmp + "/p") if n.endswith(".jpg")) == names
            print("more ok")
        except BaseException as e:      # noqa: BLE001 - quit instead of hanging
            failed.append(e)
            raise
        finally:
            self.quit()


App(application_id="io.github.douggreenak.Lighthouse.MoreTest").run([])
eng.close()
sys.exit(1 if failed else 0)

#!/usr/bin/env python3
"""Only the Angle slider takes the wheel, and straightening shows guide lines (needs a display + engine).

usage: test_straighten.py ENGINE_BINARY IMAGE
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
            def scales(w):
                if isinstance(w, Gtk.Scale):
                    yield w
                c = w.get_first_child()
                while c is not None:
                    yield from scales(c)
                    c = c.get_next_sibling()

            def wheels(w):
                m = w.observe_controllers()
                return sum(isinstance(m.get_item(i), Gtk.EventControllerScroll) for i in range(m.get_n_items()))

            angle, crop_angle = ed._scales["ashift.rotation"][0], ed.crop_angle
            pump(500)
            every = list(scales(ed))
            assert len(every) > 30
            turning = [w for w in every if wheels(w)]
            assert crop_angle in turning and set(turning) <= {angle, crop_angle}, [w.get_tooltip_text() for w in turning]
            assert wheels(angle) == 1
            assert not any(wheels(sc) for key, (sc, _v, _s) in ed._scales.items() if key != "ashift.rotation")
            ed._set_cropping(True)
            pump(2500)
            crop_angle.set_value(3.35)
            assert ed.crop_view.straightening and abs(ed.values["ashift.rotation"] - 3.35) < 1e-9
            assert ed.crop_aspect_name == "Original", ed.crop_aspect_name
            pump(2500)          # the whole turned photo arrives: wider and taller than the frame can go
            ed.crop_view.straighten()
            shown, inner = ed.crop_view._shown_rect(), ed.crop_view._image_rect()
            assert inner[2] < shown[2] * 0.99 and inner[3] < shown[3] * 0.99, (shown, inner)
            assert abs(inner[2] / inner[3] - ed._picture_ratio()) < 0.02, inner
            ed.crop_view.queue_draw()
            pump(400)
            shot = os.environ.get("SHOT")
            if shot:
                p = Gtk.WidgetPaintable(widget=win)
                snap = Gtk.Snapshot()
                p.snapshot(snap, win.get_width(), win.get_height())
                win.get_native().get_renderer().render_texture(snap.to_node(), None).save_to_png(shot)
            pump(1600)
            assert not ed.crop_view.straightening, "the lines go away once the angle is left alone"
            # a real drag to just beside level must stay there, not jump to 0 (GTK snaps to a slider's marks)
            import subprocess
            for scale in (crop_angle,):      # the crop bar's slider
                scale.set_value(0)
                pump(500)
                lo, hi = scale.get_slider_range()      # where the thumb is, at 0 degrees
                ok, mid = scale.compute_point(win, Graphene.Point().init((lo + hi) / 2, scale.get_height() / 2))
                assert ok
                ox, oy = win.get_surface_transform()
                x, y = int(mid.x + ox), int(mid.y + oy)
                for args in (["mousemove", str(x), str(y)], ["mousedown", "1"], ["mousemove", str(x + 3), str(y)],
                             ["mousemove", str(x + 6), str(y)]):
                    subprocess.run(["xdotool"] + args, check=True)
                    pump(300)
                dragged = scale.get_value()
                subprocess.run(["xdotool", "mouseup", "1"], check=True)
                pump(300)
                print("dragged to", dragged)
                assert dragged != 0, "a drag beside level snapped to it"
            crop_angle.set_value(3.35)
            pump(500)
            ed._set_cropping(False)
            pump(1500)
            hist = eng.call("get_history", imgid=ed.photo.imgid).result(30).json
            fields = [h for h in hist if h["operation"] == "ashift"][-1]["fields"]
            assert abs(fields["rotation"] - 3.35) < 1e-4, fields
            print("wheel and guides ok")
        except BaseException as e:      # noqa: BLE001 - quit instead of hanging
            failed.append(e)
            raise
        finally:
            self.quit()


App(application_id="io.github.douggreenak.Lighthouse.StraightenTest").run([])
eng.close()
sys.exit(1 if failed else 0)

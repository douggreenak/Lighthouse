#!/usr/bin/env python3
"""Fill with AI: painting over something fills it in where it was painted, on a cropped photo too; undo brings it back,
redo removes it again, and Copy settings leaves the fill behind (needs a display, an AI engine and the fill model,
downloaded when DOWNLOAD=1; skipped otherwise).

usage: test_ai_remove.py ENGINE_BINARY some_image.jpg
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
from gi.repository import Adw, GdkPixbuf, GLib  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk import settings  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(60).json[0]["imgid"]
probe = eng.call("ai_remove", imgid=imgid, strokes=[]).result(60)
if "not available in this build" in probe.text or ("not downloaded" in probe.text and os.environ.get("DOWNLOAD") != "1"):
    print("AI fill skipped: this engine has no AI support or the model is not here", flush=True)
    os._exit(0)
if "not downloaded" in probe.text:
    got = eng.call("download_ai_model", model="lighthouse-inpaint").result(1800)
    assert not got.is_error, got.text
# a crop first, so that where a thing is on screen is not where it is on the sensor
eng.call("render", input={"imgid": imgid}, width=64, height=64,
         stack=[{"operation": "crop", "params": {"cx": 0.2, "cy": 0.1, "cw": 0.9, "ch": 0.85}}]).result(60)


def picture():
    res = eng.call("render", input={"imgid": imgid}, width=600, height=600).result(120)
    assert not res.is_error, res.text
    loader = GdkPixbuf.PixbufLoader()
    loader.write(res.image_bytes)
    loader.close()
    return loader.get_pixbuf()


def changed(a, b):
    """The box (left, top, right, bottom, as fractions) of the pixels that differ, or None."""
    assert (a.get_width(), a.get_height()) == (b.get_width(), b.get_height())
    p, q = a.get_pixels(), b.get_pixels()
    stride, n, w, h = a.get_rowstride(), a.get_n_channels(), a.get_width(), a.get_height()
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            o = y * stride + x * n
            if max(abs(p[o + c] - q[o + c]) for c in range(3)) > 6:
                xs.append(x)
                ys.append(y)
    return (min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h) if xs else None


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
        os._exit(0)

    def _run(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(8000, lambda: w.store.get_n_items() == 1)
        w.open_editor(w.store.get_item(0))
        pump(15000, lambda: w.editor is not None and not w.editor._loading)
        ed = w.editor
        pump(3000)
        before = picture()
        ed.spot_panel.spots.radius = 0.06
        ed.spot_panel.paint.set_active(True)
        ed.spot_panel.ai.set_active(True)
        pump(300)
        ed._removing.shape["points"].extend([[0.45, 0.55], [0.55, 0.55]])
        ed._remove_painted()
        assert ed._loading, "the fill is under way"
        pump(180000, lambda: not ed._loading)
        pump(3000)
        assert not ed.spot_panel.spots.spots, "no heal spots: the fill is not one"
        filled = picture()
        box = changed(before, filled)
        assert box, "nothing changed"
        assert box[0] > 0.3 and box[2] < 0.7 and box[1] > 0.4 and box[3] < 0.7, box
        assert box[0] < 0.5 < box[2] and box[1] < 0.55 < box[3], box

        history = eng.call("get_history", imgid=imgid).result(60).json
        copied = [e["operation"] for e in settings.stack_from_history(history)]
        assert "crop" in copied and "lighthousefill" not in copied, copied

        ed.undo()
        pump(3000)
        pump(60000, lambda: not ed._loading)
        pump(2000)
        assert changed(before, picture()) is None, "undo brings back what was removed"
        ed.redo()
        pump(3000)
        pump(60000, lambda: not ed._loading)
        pump(2000)
        assert changed(filled, picture()) is None, "redo removes it again"
        print("AI fill ok: filled %s, undone and redone" % (tuple(round(v, 2) for v in box),), flush=True)


App(application_id="org.example.AiFill").run([])

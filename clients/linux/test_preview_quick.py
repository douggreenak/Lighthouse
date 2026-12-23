#!/usr/bin/env python3
"""Opening a raw photo shows the camera's stored preview (sharper than the grid thumbnail) at once, and a photo seen in an
earlier session shows its finished picture while the new render is made (needs a display + engine).

usage: test_preview_quick.py ENGINE_BINARY RAW_OR_JPEG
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

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["LIGHTHOUSE_CACHE_DIR"] = tmp + "/cache"
from lighthouse_gtk import app as A, editor as E  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

shutil.copy(sys.argv[2], tmp + "/a" + os.path.splitext(sys.argv[2])[1])
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result(120)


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

    def _run(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(3000, lambda: w.store.get_n_items() and w.store.get_item(0).texture is not None)
        photo = w.store.get_item(0)
        thumb_w = photo.texture.get_width()
        marks = {}
        orig_show, orig_done = E.EditorPage._show_interim, E.EditorPage._preview_done

        def show(ed, data, rank):
            had = ed._interim
            orig_show(ed, data, rank)
            if ed._interim > had:
                marks.setdefault(("interim", rank), GLib.get_monotonic_time())

        def done(ed, seq, fut):
            marks.setdefault("render", GLib.get_monotonic_time())
            return orig_done(ed, seq, fut)
        E.EditorPage._show_interim, E.EditorPage._preview_done = show, done
        w.open_editor(photo)
        pump(10000, lambda: w.editor._shown)
        ed = w.editor
        assert ed._shown, "the render arrives"
        assert ("interim", 1) in marks, ("the camera's stored preview was shown", marks)
        assert marks[("interim", 1)] <= marks["render"], "and before the render"
        pump(1500)
        stored = os.listdir(tmp + "/cache/previews")
        assert stored, "the finished picture was kept on disk"
        # a later session: the kept picture is shown too
        marks.clear()
        w.close_editor() if hasattr(w, "close_editor") else ed.set_zoom(False)
        w.drop_cached_preview()         # what a later session starts with: only the picture on disk
        w.open_editor(photo)
        pump(10000, lambda: w.editor._shown)
        assert ("interim", 2) in marks, ("the kept picture was shown", marks)
        assert marks[("interim", 2)] <= marks["render"], "and before the render"
        pt = ed.picture.get_paintable()
        print("preview quick ok, thumbnail %d px, kept %d" % (thumb_w, len(stored)))
        sys.stdout.flush()
        os._exit(0)


App(application_id="org.lighthouse.test.previewquick").run([])

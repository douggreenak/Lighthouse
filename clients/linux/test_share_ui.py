#!/usr/bin/env python3
"""The window when the share with the photos is disconnected and comes back: it says so, keeps the thumbnails, keeps an
edit made meanwhile, and catches up by itself (needs a display + engine).

usage: test_share_ui.py ENGINE_BINARY IMAGE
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
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A, relink  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

relink.CHECK_SECONDS = 1
share = tmp + "/share/Trip"
os.makedirs(share)
for n in range(3):
    shutil.copy(sys.argv[2], "%s/p%d.jpg" % (share, n))
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=share).result(120)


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
        pump(8000, lambda: w.store.get_n_items() == 3 and w.store.get_item(0).texture and w._folder_states)
        assert w.store.get_n_items() == 3 and not w.folder_banner.get_revealed()

        os.rename(tmp + "/share", tmp + "/unplugged")
        os.makedirs(tmp + "/share")                     # an unmounted share leaves its mount folder, empty
        pump(10000, lambda: w.folder_banner.get_revealed())
        assert w.folder_banner.get_revealed(), "the window says the share is gone"
        assert "disconnected" in w.folder_banner.get_title(), w.folder_banner.get_title()
        assert w.get_visible_dialog() is None, "a disconnected share is not something to relink"
        row = w.roll_list.get_row_at_index(1)
        assert row.warning.get_visible()
        photo = w.store.get_item(0)
        assert photo.texture is not None, "the thumbnail stays"

        w.open_editor(photo)
        pump(10000, lambda: w.editor is not None and "cannot be reached" in w.editor.status.get_text())
        assert "cannot be reached" in w.editor.status.get_text(), w.editor.status.get_text()
        w.editor.values["exposure.exposure"] = 0.6 if "exposure.exposure" in w.editor.values else 0.0
        eng.call("render", input={"imgid": photo.imgid}, width=64, height=64,
                 stack=[{"operation": "exposure", "params": {"exposure": 0.6}}]).result(60)

        os.rmdir(tmp + "/share")
        os.rename(tmp + "/unplugged", tmp + "/share")
        pump(10000, lambda: not w.folder_banner.get_revealed())
        assert not w.folder_banner.get_revealed(), "the banner goes away"
        assert not row.warning.get_visible()
        pump(2000)
        hist = eng.call("get_history", imgid=photo.imgid).result(60).json
        kept = [h for h in hist if h["operation"] == "exposure"]
        assert kept and abs(kept[-1]["fields"]["exposure"] - 0.6) < 1e-4, kept
        print("share ui ok", flush=True)


App(application_id="org.lighthouse.TestShareUi").run([])

#!/usr/bin/env python3
"""The import dialog's presets: saved settings come back when the preset is chosen (needs a display + engine).

usage: test_mask_overlay.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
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


class App(Adw.Application):
    passed = False

    def do_activate(self):
        try:
            self.scenario()
            self.passed = True
        finally:        # a failed assertion must end the app and fail the test, not leave it running or exit 0
            self.quit()

    def scenario(self):
        import tempfile
        from lighthouse_gtk.ingest import IngestDialog
        from lighthouse_gtk.ingest_presets import IngestPresets
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2000)
        store = IngestPresets(os.path.join(tempfile.mkdtemp(), "p.json"))
        store.save("Wedding", destination="/photos/wed", rename="{name}.{ext}", backup="/bak", keywords="wedding, 2026")
        dlg = IngestDialog(w, store)
        dlg.present(w)
        pump(1500)
        assert dlg.preset_row.get_selected() == 1, "the last preset used comes back"
        assert dlg.paths["destination"] == "/photos/wed" and dlg.paths["backup"] == "/bak"
        assert dlg.rename.get_text() == "{name}.{ext}" and dlg.keywords.get_text() == "wedding, 2026"
        assert dlg.delete_btn.get_sensitive()
        dlg.preset_row.set_selected(0)
        pump(300)
        assert not dlg.delete_btn.get_sensitive()
        dlg.rename.set_text("{date}_{name}.{ext}")
        dlg.paths["destination"] = "/photos/trip"
        dlg.preset_row.set_selected(1)
        dlg._delete_preset(None)
        assert store.names() == [] and dlg.preset_row.get_selected() == 0
        # a card was inserted: the window offers it, and the dialog opens with the card as its source
        opened = []
        orig = A.LibraryWindow._ingest
        A.LibraryWindow._ingest = lambda self, *a, source=None: opened.append(source)
        w.card_inserted("/run/media/x/EOS/DCIM", "EOS_DIGITAL", 42)
        pump(300)
        A.LibraryWindow._ingest = orig
        dlg2 = IngestDialog(w, store)
        dlg2.set_source("/run/media/x/EOS/DCIM")
        assert dlg2.paths["source"] == "/run/media/x/EOS/DCIM" and dlg2.rows["source"].get_subtitle() == "/run/media/x/EOS/DCIM"
        print("ingest dialog presets ok")


app = App()
app.run([])
sys.exit(0 if app.passed else 1)

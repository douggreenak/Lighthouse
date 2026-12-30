#!/usr/bin/env python3
"""The Proof menu of the editor: choosing a profile redraws the picture proofed, Off brings it back (needs a display +
engine).

usage: test_proof_ui.py ENGINE_BINARY IMAGE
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
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)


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
        pump(10000, lambda: w.editor is not None and w.editor._shown and w.editor._last_png)
        ed = w.editor
        pump(3000)
        plain = ed._last_png
        ed.proof_btn.popup()
        pump(10000, lambda: len(ed._proof_paths) > 2)
        assert len(ed._proof_paths) > 2, "the profiles are listed"
        paper = next((i for i, p in enumerate(ed._proof_paths) if p and "newsprint" in p.lower()), 2)
        ed.proof_choice.set_selected(paper)
        pump(15000, lambda: ed._last_png != plain)
        assert ed._last_png != plain and ed.proof_btn.get_label() == "Proofing"
        proofed = ed._last_png
        ed.proof_warn.set_active(True)
        pump(15000, lambda: ed._last_png != proofed)
        assert ed._last_png != proofed
        ed.proof_choice.set_selected(0)
        pump(15000, lambda: ed._last_png == plain)
        assert ed._last_png == plain and ed.proof_btn.get_label() == "Proof"
        print("proof ui ok", flush=True)


App(application_id="org.lighthouse.TestProof").run(None)

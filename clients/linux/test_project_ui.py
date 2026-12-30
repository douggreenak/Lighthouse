#!/usr/bin/env python3
"""A project opened where its photos are not: the window says so and relinks them; folders in the sidebar can be renamed;
the merge window holds its settings (needs a display + engine).

usage: test_project_ui.py ENGINE_BINARY IMAGE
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
from lighthouse_gtk.merge_dialog import MergeDialog, defaults  # noqa: E402

old = tmp + "/old-computer/Trip"
os.makedirs(old)
for n in range(3):
    shutil.copy(sys.argv[2], "%s/p%d.jpg" % (old, n))
cfg = tmp + "/project"
eng = Engine(cfg, sys.argv[1])
eng.call("import_images", folder=old).result(120)
eng.close()
new = tmp + "/this-computer/Photos/Trip"            # the photos now: another place, the same folder name
os.makedirs(os.path.dirname(new))
shutil.move(old, new)
eng = Engine(cfg, sys.argv[1])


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
        seen = []
        orig_pick = relink.RelinkDialog._pick

        def pick(dlg, title, then):                  # the folder chooser answers at once
            seen.append(title)
            then(os.path.dirname(new))
        relink.RelinkDialog._pick = pick
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(6000, lambda: getattr(w, "_missing", None))
        assert w._missing, "the photos are not where the project says"
        assert w._relink_asked, "the user is told"
        dlg = [d for d in [w.get_visible_dialog()] if d is not None]
        assert dlg and isinstance(dlg[0], relink.RelinkDialog), dlg
        dlg[0]._locate_all()                        # "they are all in one folder": its parent holds Trip
        pump(5000, lambda: dlg[0].changed)
        assert dlg[0].changed and not dlg[0].rows, "relinked"
        dlg[0].close()
        pump(5000, lambda: w.rolls and w.rolls[0]["folder"] == new)
        assert w.store.get_n_items() == 3
        assert [r["folder"] for r in w.rolls] == [new], w.rolls
        # a name for the folder
        rd = w.rolls[0]
        w.rename_roll(rd)
        top = w.get_visible_dialog()
        top.get_extra_child().get_first_child().set_text("Iceland, summer")
        top.emit("response", "rename")
        pump(3000, lambda: any(getattr(r, "rolldata", None) and w.rolls and w.rolls[0].get("renamed") for r in [w.roll_list.get_row_at_index(1)]))
        assert w.rolls[0]["name"] == "Iceland, summer", w.rolls
        assert w.roll_list.get_row_at_index(1).get_title() == "Iceland, summer"
        # the merge window
        d = MergeDialog("hdr", 3)
        assert d.chosen() == dict(defaults("hdr")), (d.chosen(), defaults("hdr"))
        d.widgets["align"].set_active(False)
        d.widgets["exposure"].set_value(0.8)
        d.hide_row.set_selected(1)
        got = []
        d.on_done = lambda settings, hide: got.append((settings, hide))
        d._go(None)
        assert got and got[0][0]["align"] == 0 and abs(got[0][0]["exposure"] - 0.8) < 1e-6 and got[0][1] is True, got
        p = MergeDialog("panorama", 4, {"confidence": 0.3, "crop": 0}, False, redo=True)
        assert p.chosen()["confidence"] == 0.3 and p.chosen()["crop"] == 0, p.chosen()
        print("project ui ok")
        sys.stdout.flush()
        os._exit(0)


App(application_id="org.lighthouse.test.projectui").run([])

"""Paste, sync and reset on several photos can be taken back, with the button of the message or Ctrl+Z in the grid.
Usage: test_undo_edits.py ENGINE IMAGE"""
import os, shutil, sys, tempfile
import tmpclean  # noqa: F401
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.develop import neutral_values, stack_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp()
for name in "abc":
    shutil.copy(sys.argv[2], "%s/%s.jpg" % (tmp, name))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result(120)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        GLib.MainContext.default().iteration(False)


def edits(photo):
    return [(m["operation"], str(sorted(m.items()))) for m in eng.call("get_history", imgid=photo.imgid).result(60).json
            if m.get("enabled", True)]


def expose(photo, ev):
    values = neutral_values()
    values["exposure.exposure"] = ev
    eng.call("render", input={"imgid": photo.imgid}, width=64, height=64, stack=stack_for(values, set())).result(120)


class App(Adw.Application):
    def do_activate(self):
        try:
            w = A.LibraryWindow(self, eng)
            toasts = []
            show = w.toasts.add_toast
            w.toasts.add_toast = lambda t: (toasts.append(t), show(t))
            w.present()
            pump(1500)
            a, b, c = [w.store.get_item(i) for i in range(3)]
            expose(a, 1.0)
            expose(b, -0.5)                  # c has no edits at all
            before = [edits(p) for p in (a, b, c)]
            assert before[0] != before[1] != before[2], before
            w.selection.select_all()

            def undone(how, *changed):
                pump(1500)
                now = [edits(p) for p in (a, b, c)]
                assert now != before, "%s changed nothing" % how
                assert toasts[-1].get_button_label() == "Undo", (how, toasts[-1].get_title())
                if how == "sync":
                    w.undo_cull()
                else:
                    toasts[-1].emit("button-clicked")
                    toasts[-1].dismiss()
                pump(1500)
                assert [edits(p) for p in (a, b, c)] == before, (how, [edits(p) for p in (a, b, c)], before)
                assert not w._cull_undo, "used up"

            w.sync_settings()
            undone("sync")
            w.reset_edits()
            undone("reset")
            w.clipboard = stack_for(dict(neutral_values(), **{"exposure.exposure": 2.0}), set())
            w.paste_settings()
            undone("paste")
            print("undo edits ok")
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)
        self.quit()


App(application_id="test.undoedits").run([])
eng.close()

"""Closing a tool in the editor gives the keyboard back to the photo, not to a button of the panel that comes up (the
first one is "Reset all").
Usage: test_panel_focus.py ENGINE IMAGE"""
import os, shutil, sys, tempfile
import tmpclean  # noqa: F401
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp()
shutil.copy(sys.argv[2], tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result(120)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        GLib.MainContext.default().iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            w = A.LibraryWindow(self, eng)
            w.present()
            pump(1500)
            w.open_editor(w.store.get_item(0))
            pump(1500)
            ed = w.editor
            for btn in [ed.mask_btn] + list(ed.tool_btns.values()):
                btn.set_active(True)
                pump(400)
                inside = next(x for x in walk(ed.side.get_visible_child()) if isinstance(x, Gtk.Button) and x.get_mapped() and x.is_sensitive())
                inside.grab_focus()
                pump(50)
                btn.set_active(False)
                pump(400)
                assert not isinstance(w.get_focus(), Gtk.Button), (btn.get_label(), w.get_focus(), w.get_focus().get_label())
            # Escape with the keyboard on a slider closes the photo; it used to slide the list of folders over it
            scale = next(iter(ed._scales.values()))[0]
            scale.grab_focus()
            assert ed._on_key(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0)), "the editor takes the key"
            pump(500)
            assert w.editor is None and not w.split.get_collapsed(), "back in the grid, the folders beside it"
            w._sidebar_hidden = True
            w._fit_sidebar()
            assert w._on_window_key(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0)) and not w.split.get_collapsed()
            print("panel focus ok")
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)
        self.quit()


def walk(x):
    c = x.get_first_child()
    while c is not None:
        yield c
        yield from walk(c)
        c = c.get_next_sibling()


App().run([])

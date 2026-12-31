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


def walk(w):
    yield w
    c = w.get_first_child()
    while c:
        yield from walk(c)
        c = c.get_next_sibling()


def edits(photo):
    return [(m["operation"], str(sorted(m.items()))) for m in eng.call("get_history", imgid=photo.imgid).result(60).json
            if m.get("enabled", True)]


def expose(photo, ev):
    values = neutral_values()
    values["exposure.exposure"] = ev
    eng.call("render", input={"imgid": photo.imgid}, width=64, height=64, stack=stack_for(values, set())).result(120)


def wait(done, seconds=60):
    """Pump until done() is true: a busy build machine needs longer than any fixed pause."""
    end = GLib.get_monotonic_time() + seconds * 1000000
    while not done() and GLib.get_monotonic_time() < end:
        pump(100)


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

            seen = [0]      # toasts already dealt with

            def undone(how, *changed):
                # the toast comes when the engine has done every photo
                wait(lambda: len(toasts) > seen[0] and toasts[-1].get_button_label() == "Undo")
                pump(500)
                now = [edits(p) for p in (a, b, c)]
                assert now != before, "%s changed nothing" % how
                assert toasts[-1].get_button_label() == "Undo", (how, toasts[-1].get_title())
                if how == "sync":
                    w.undo_cull()
                else:
                    toasts[-1].emit("button-clicked")
                    toasts[-1].dismiss()
                wait(lambda: [edits(p) for p in (a, b, c)] == before)
                pump(1500)
                seen[0] = len(toasts)
                assert [edits(p) for p in (a, b, c)] == before, (how, [edits(p) for p in (a, b, c)], before)
                assert not w._cull_undo, "used up"

            w.sync_settings()
            undone("sync")
            w.reset_edits()
            undone("reset")
            w.clipboard = stack_for(dict(neutral_values(), **{"exposure.exposure": 2.0}), set())
            w.paste_settings()
            undone("paste")
            # a preset onto all of them, picked in the window that asks which
            assert not eng.call("save_style", name="Mine", imgid=a.imgid).result(60).is_error
            w.apply_preset()
            pump(1000)
            dlg = w.get_visible_dialog()
            assert dlg.get_title() == "Apply a preset to 3 photos", dlg.get_title()
            next(x for x in walk(dlg) if isinstance(x, Gtk.Button) and x.get_label() == "Mine").emit("clicked")
            undone("preset")
            # a photo edited after the change keeps that work: Ctrl+Z takes the others back and says so (issue 332)
            w.clipboard = stack_for(dict(neutral_values(), **{"exposure.exposure": 2.0}), set())
            w.paste_settings()
            wait(lambda: len(toasts) > seen[0] and toasts[-1].get_button_label() == "Undo")
            pump(500)
            expose(a, 0.25)
            later = edits(a)
            w.undo_cull()
            wait(lambda: [edits(p) for p in (b, c)] == before[1:])
            wait(lambda: "left as it is" in (toasts[-1].get_title() or ""))
            pump(1500)
            seen[0] = len(toasts)
            assert edits(a) == later, "the later edit stays"
            assert [edits(p) for p in (b, c)] == before[1:], "the others are taken back"
            assert toasts[-1].get_title() == "Undid the change to 2 photos; 1 edited since was left as it is", toasts[-1].get_title()
            # the photo menu: every entry does something, and the ones for marks do what they say
            def entries(menu):
                for i in range(menu.get_n_items()):
                    for link in ("section", "submenu"):
                        sub = menu.get_item_link(i, link)
                        if sub is not None:
                            yield from entries(sub)
                    act = menu.get_item_attribute_value(i, "action", None)
                    if act is not None:
                        target = menu.get_item_attribute_value(i, "target", None)
                        yield menu.get_item_attribute_value(i, "label", None).get_string(), act.get_string(), target
            found = {label: (act, target) for label, act, target in entries(w._photo_menu([a, b, c]))}
            missing = [act for act, _t in found.values() if w.lookup_action(act.split(".", 1)[1]) is None]
            assert not missing, missing
            for label in ("\u2605" * 3, "Green", "Flag as pick"):
                act, target = found[label]
                w.lookup_action(act.split(".", 1)[1]).activate(target)
            assert all(p.rating == 3 and p.labels == ["green"] and p.flagged for p in (a, b, c)), (a.rating, a.labels, a.flagged)
            print("undo edits ok")
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)
        self.quit()


App(application_id="test.undoedits").run([])
eng.close()

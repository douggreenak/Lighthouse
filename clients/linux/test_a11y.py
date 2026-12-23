#!/usr/bin/env python3
"""Every control the library and the editor show has a name a screen reader can say (needs a display + engine).

A button with only an icon, a slider, a text field or a drop-down needs a label, a tooltip or an accessible label
set on purpose. This walks both windows and lists what has none.

usage: test_a11y.py ENGINE_BINARY IMAGE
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

# remember every widget that was given an accessible label, since GTK has no getter for it
LABELLED = set()
_orig = Gtk.Accessible.update_property


def _recording(self, props, values):
    if Gtk.AccessibleProperty.LABEL in props:
        LABELLED.add(hash(self))
    return _orig(self, props, values)


Gtk.Accessible.update_property = _recording

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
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


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def ancestors(widget):
    p = widget.get_parent()
    while p is not None:
        yield p
        p = p.get_parent()


def has_text_child(widget):
    return any(isinstance(w, Gtk.Label) and w.get_text().strip() for w in walk(widget) if w is not widget)


def unnamed(root):
    """Widgets under root that a screen reader would announce with no name."""
    bad = []
    for w in walk(root):
        if not w.get_visible() and not isinstance(w, Gtk.Scale):
            pass
        if isinstance(w, (Gtk.ToggleButton, Gtk.MenuButton, Gtk.Button)) and not isinstance(w, Gtk.CheckButton):
            # buttons that sit inside another control (a spin button's arrows, a scale's) name themselves
            if isinstance(w.get_parent(), (Gtk.SpinButton, Gtk.Range, Gtk.MenuButton)):
                continue
            # libadwaita's own back button and window controls name themselves
            if any(type(a).__name__ in ("AdwBackButton", "GtkWindowControls", "WindowControls", "BackButton") for a in ancestors(w)):
                continue
            named = bool(w.get_label()) if hasattr(w, "get_label") else False
            if not named and not has_text_child(w) and not w.get_tooltip_text() and hash(w) not in LABELLED:
                bad.append(("button", w))
        elif isinstance(w, Gtk.Scale):
            if not w.get_tooltip_text() and hash(w) not in LABELLED and not w.get_parent().get_tooltip_text():
                # a slider inside a row that carries a label is named by the row
                if not any(isinstance(s, Gtk.Label) and s.get_text().strip() for s in walk(w.get_parent())):
                    bad.append(("slider", w))
        elif isinstance(w, (Gtk.Entry, Gtk.SearchEntry, Gtk.SpinButton, Gtk.Switch, Gtk.DropDown)):
            if isinstance(w.get_parent(), (Gtk.SpinButton, Adw.EntryRow)):
                continue
            if not w.get_tooltip_text() and hash(w) not in LABELLED and not (getattr(w, "get_placeholder_text", None) and w.get_placeholder_text()):
                if not has_text_child(w.get_parent()) or isinstance(w, Gtk.Switch) is False and isinstance(w, Gtk.Entry):
                    bad.append((type(w).__name__.lower(), w))
    return bad


def describe(kind, w):
    chain, p = [], w
    while p is not None and len(chain) < 4:
        chain.append(type(p).__name__ + ("#" + p.get_name() if p.get_name() and p.get_name() != type(p).__name__ else ""))
        p = p.get_parent()
    return "%s: %s" % (kind, " < ".join(chain))


class App(Adw.Application):
    def do_activate(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2500)
        kinds = {}
        for x in walk(w):
            kinds[type(x).__name__] = kinds.get(type(x).__name__, 0) + 1
        print("checked", sum(kinds.get(k, 0) for k in ("Button", "ToggleButton", "MenuButton", "Scale", "Entry")), "controls in the library")
        problems = [describe(k, x) for k, x in unnamed(w)]
        w.open_editor(w.store.get_item(0))
        pump(3000)
        problems += ["editor " + describe(k, x) for k, x in unnamed(w.editor)]
        kinds = {}
        for x in walk(w.editor):
            kinds[type(x).__name__] = kinds.get(type(x).__name__, 0) + 1
        print("checked", sum(kinds.get(k, 0) for k in ("Button", "ToggleButton", "MenuButton", "Scale", "Entry", "SpinButton", "DropDown")), "controls in the editor")
        w.close_editor()
        if problems:
            print("controls with no name:")
            print("\n".join("  " + p for p in sorted(set(problems))))
            self.failed = True
        else:
            print("a11y ok")
        self.quit()


app = App()
app.failed = False
app.run([])
sys.exit(1 if app.failed else 0)

"""The list of presets, as the editor's Presets button and the library's "Apply a preset" window show it."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402
from .presets import is_camera, parse_list, sections  # noqa: E402


def fetch(engine, then):
    """Read the presets; `then` gets the list, on the main loop."""
    def done(fut):
        try:
            styles = fut.result().json.get("styles", [])
        except (EngineError, ValueError, AttributeError):
            styles = []
        GLib.idle_add(lambda: then(parse_list(styles)) and GLib.SOURCE_REMOVE)
    engine.call("list_styles", limit=2000).add_done_callback(done)


def fill(box, presets, query, pick, look=None):
    """Fill `box` with a button for each preset that matches; `pick` is called with the one clicked, and `look` with the
    one the pointer or the keyboard is on, or None when it leaves."""
    child = box.get_first_child()
    while child:
        box.remove(child)
        child = box.get_first_child()
    found = sections(presets, query)
    if not found:
        box.append(Gtk.Label(label="No presets", css_classes=["dim-label"], margin_top=12))
    cameras = None
    for heading, items in found:
        into = box
        if is_camera(heading):
            if cameras is None:         # folded, unless something was searched for
                cameras = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                box.append(Gtk.Expander(label="Camera styles", child=cameras, margin_top=12, expanded=bool(query.strip())))
            into, heading = cameras, heading.split(" / ", 1)[-1]
        into.append(Gtk.Label(label=heading, xalign=0, css_classes=["heading"], wrap=True, margin_top=8, margin_start=4))
        for p in items:
            b = Gtk.Button(label=p.title, css_classes=["flat"])
            b.get_child().set_xalign(0)
            b.connect("clicked", lambda _b, p=p: pick(p))
            if look:
                over = Gtk.EventControllerMotion()
                over.connect("enter", lambda _c, _x, _y, p=p: look(p))
                over.connect("leave", lambda _c: look(None))
                b.add_controller(over)
                keys = Gtk.EventControllerFocus()
                keys.connect("enter", lambda _c, p=p: look(p))
                keys.connect("leave", lambda _c: look(None))
                b.add_controller(keys)
            into.append(b)


def choose(window, engine, count, pick):
    """Ask which preset to put on `count` photos."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=12, margin_end=12, margin_bottom=12)
    search = Gtk.SearchEntry(placeholder_text="Search presets", margin_start=12, margin_end=12, margin_top=6, margin_bottom=6)
    view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
    view.add_top_bar(Adw.HeaderBar())
    view.add_top_bar(search)
    dlg = Adw.Dialog(title="Apply a preset to %d photo%s" % (count, "" if count == 1 else "s"),
                     content_width=400, content_height=560, child=view)
    got = []

    def picked(preset):
        dlg.close()
        pick(preset)

    def show(presets):
        got[:] = presets
        fill(box, got, search.get_text(), picked)

    search.connect("search-changed", lambda _e: fill(box, got, search.get_text(), picked))
    fetch(engine, show)
    dlg.present(window)
    search.grab_focus()
    return dlg

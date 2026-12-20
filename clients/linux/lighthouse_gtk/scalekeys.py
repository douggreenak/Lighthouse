"""The arrow keys always change the picture in the editor, never a slider, and the mouse wheel scrolls the panel, never
a slider (Ctrl and the wheel is the way to nudge one).

A slider handles the arrows itself before anything above it hears them, and the tool panels are popovers the window
never sees, so each slider gets its own capture-phase handler. The editor sets `handler` while it is open.
"""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

handler = None          # called with the key; True when it changed the picture

ARROWS = (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down)
_MODS = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK


def _pressed(_ctl, keyval, _code, state):
    return bool(handler is not None and keyval in ARROWS and not state & _MODS and handler(keyval))


def _scrolled(ctl, _dx, dy):
    """A plain wheel turn over a slider scrolls the panel it is in. Left to GTK, scrolling a long panel changes every
    slider the pointer passes over, which edits the photo without the user meaning to. Ctrl+wheel still moves the slider."""
    if ctl.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
        return False
    box = ctl.get_widget().get_ancestor(Gtk.ScrolledWindow)
    if box is not None:
        adj = box.get_vadjustment()
        adj.set_value(max(adj.get_lower(), min(adj.get_upper() - adj.get_page_size(),
                                               adj.get_value() + dy * adj.get_page_size() ** (2.0 / 3.0))))
    return True


def attach(scale):
    """Send plain arrow keys on this slider to the picture and plain wheel turns to its panel. Returns the slider."""
    ctl = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    ctl.connect("key-pressed", _pressed)
    scale.add_controller(ctl)
    wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                      propagation_phase=Gtk.PropagationPhase.CAPTURE)
    wheel.connect("scroll", _scrolled)
    scale.add_controller(wheel)
    return scale

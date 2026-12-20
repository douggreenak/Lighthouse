"""The arrow keys always change the picture in the editor, never a slider.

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


def attach(scale):
    """Send plain arrow keys on this slider to the picture. Returns the slider."""
    ctl = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    ctl.connect("key-pressed", _pressed)
    scale.add_controller(ctl)
    return scale

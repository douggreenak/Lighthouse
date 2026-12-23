"""The mouse wheel moves one slider only, the crop's Angle; over every other slider it scrolls the panel as usual.

GTK gives each slider a wheel handler of its own, so scrolling the edit panel changed whatever passed under the pointer.
"""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

FINE, COARSE = 0.05, 0.5      # degrees for one notch of the wheel, and with Shift


def ignore(scale):
    """Leave the wheel to whatever holds `scale`."""
    controllers = scale.observe_controllers()
    for c in [controllers.get_item(i) for i in range(controllers.get_n_items())]:
        if isinstance(c, Gtk.EventControllerScroll):
            scale.remove_controller(c)


def turns(scale):
    """The wheel turns the photo: up raises the angle, a notch is FINE degrees (COARSE with Shift)."""
    ignore(scale)
    scale.set_digits(2)

    def scrolled(ctl, dx, dy):
        shift = ctl.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK
        d = dy or dx                                           # some systems turn Shift and the wheel sideways
        step = COARSE if shift else FINE
        unit = getattr(ctl, "get_unit", None)                  # GTK 4.8 and newer
        if unit is not None and unit() == Gdk.ScrollUnit.SURFACE:
            d /= 20.0                                          # a touchpad reports pixels, not notches
        scale.set_value(round(scale.get_value() - d * step, 3))
        return True

    wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES,
                                      propagation_phase=Gtk.PropagationPhase.CAPTURE)
    wheel.connect("scroll", scrolled)
    scale.add_controller(wheel)
    return scrolled

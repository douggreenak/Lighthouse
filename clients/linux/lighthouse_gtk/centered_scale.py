"""A slider whose colored bar grows from its neutral value, so that a glance shows what was changed and which way."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Graphene, Gtk  # noqa: E402

THUMB = 20               # pixels across, as drawn


def bar(lower, upper, neutral, start, length, thumb, thumb_left, thumb_right):
    """(x, width) of the bar, or None with the thumb on the neutral value. The track is `length` pixels from `start`,
    of which the thumb takes `thumb`."""
    if upper <= lower:
        return None
    x = start + thumb / 2 + (neutral - lower) / (upper - lower) * (length - thumb)
    if x < thumb_left:
        return x, thumb_left - x
    if x > thumb_right:
        return thumb_right, x - thumb_right
    return None


class CenteredScale(Gtk.Scale):
    __gtype_name__ = "LighthouseCenteredScale"

    def __init__(self, neutral, **props):
        super().__init__(has_origin=False, **props)
        self.neutral = neutral
        self.connect("value-changed", lambda s: s.queue_draw())

    def _parts(self):
        """The track and its thumb."""
        child = self.get_first_child()
        while child is not None and child.get_css_name() != "trough":
            child = child.get_next_sibling()
        thumb = child.get_first_child() if child is not None else None
        while thumb is not None and thumb.get_css_name() != "slider":
            thumb = thumb.get_next_sibling()
        return child, thumb

    def do_snapshot(self, snapshot):
        Gtk.Scale.do_snapshot(self, snapshot)
        track, thumb = self._parts()
        if thumb is None:
            return
        ok, t = track.compute_bounds(self)
        ok2, s = thumb.compute_bounds(self)
        found, color = self.get_style_context().lookup_color("accent_bg_color")
        if not (ok and ok2 and found):
            return
        middle, half = s.get_x() + s.get_width() / 2, min(s.get_width(), THUMB) / 2     # next to marks it has a clear rim
        adj = self.get_adjustment()
        part = bar(adj.get_lower(), adj.get_upper(), self.neutral, t.get_x(), t.get_width(),
                   thumb.measure(Gtk.Orientation.HORIZONTAL, -1)[1], middle - half, middle + half)
        if part:
            snapshot.append_color(color, Graphene.Rect().init(part[0], t.get_y(), part[1], t.get_height()))

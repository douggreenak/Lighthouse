"""The spots drawn on the picture: a circle on each target, a dashed circle on its source, a line between."""
import copy
import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from .region_view import picture_rect  # noqa: E402


class SpotOverlay(Gtk.DrawingArea):
    """`get_panel()` gives the SpotPanel (or None before it is made); `moved()` follows each change."""

    def __init__(self, picture, get_panel, moved):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.picture, self.get_panel, self.moved = picture, get_panel, moved
        self._grab = None
        self.set_draw_func(self._draw)
        self.gesture = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.gesture.connect("drag-begin", self._begin)
        self.gesture.connect("drag-update", self._update)
        self.gesture.connect("drag-end", self._end)
        self._start = (0.0, 0.0)

    def _rect(self):
        return picture_rect(self, self.picture)

    def _begin(self, gesture, x, y):
        panel = self.get_panel()
        if panel is None or not panel.placing:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        rect = self._rect()
        self._start = (x, y)
        hit = panel.spots.hit(x, y, rect)
        if hit is None and panel.spots.add(x, y, rect) is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if hit:
            panel.spots.selected = hit[0]
            self._grab = hit + (copy.deepcopy(panel.spots.spots[hit[0]]),)
        panel.refresh()
        self.queue_draw()
        if not hit:
            self.moved()

    def _update(self, _g, dx, dy):
        panel = self.get_panel()
        if panel is None or self._grab is None:
            return
        i, part, start = self._grab
        if i >= len(panel.spots.spots) or (dx, dy) == (0, 0):
            return
        panel.spots.drag(i, part, start, dx, dy, self._rect())
        self.queue_draw()
        self.moved()

    def _end(self, *_a):
        self._grab = None

    def _draw(self, _area, cr, w, h):
        panel = self.get_panel()
        rect = self._rect()
        if panel is None or rect[2] <= 0 or not panel.get_mapped():
            return              # only while Heal is open: in the other tools they would cover the photo
        if panel.paint.get_active():
            return              # painting to remove: the result is what to look at
        if len(panel.spots.spots) > 8 and not panel.placing:
            return              # the many circles of an AI Remove would hide the result; "Place spots" shows them again
        unit = min(rect[2], rect[3])

        def circle(c, r, dashed=False, chosen=False):
            cx, cy = rect[0] + c[0] * rect[2], rect[1] + c[1] * rect[3]
            cr.new_sub_path()
            cr.arc(cx, cy, max(r * unit, 3), 0, 2 * math.pi)
            cr.set_source_rgba(0, 0, 0, 0.55)
            cr.set_line_width(4)
            cr.set_dash([])
            cr.stroke_preserve()
            cr.set_source_rgba(*((1, 0.5, 0.15, 1) if chosen else (1, 1, 1, 0.95)))
            cr.set_line_width(2.5 if chosen else 1.5)
            cr.set_dash([5, 4] if dashed else [])
            cr.stroke()
            return cx, cy

        cr.rectangle(*rect)
        cr.clip()
        for s in panel.spots.spots:
            tx, ty = circle(s.target, s.radius, chosen=s is panel.spots.current())
            sx, sy = circle(s.source, s.radius, True)
            cr.move_to(tx, ty)
            cr.line_to(sx, sy)
            cr.set_source_rgba(1, 1, 1, 0.6)
            cr.set_line_width(1)
            cr.set_dash([])
            cr.stroke()

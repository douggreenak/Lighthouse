"""The selected local adjustment's mask drawn on the picture, with handles to drag (the geometry is in local_overlay)."""
import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from . import local  # noqa: E402
from . import local_overlay as geo  # noqa: E402


class MaskOverlay(Gtk.DrawingArea):
    """`get_adjustment()` gives what to draw (or None); `moved()` follows each drag step, `released()` the end."""

    def __init__(self, picture, get_adjustment, moved, released):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.picture, self.get_adjustment, self.moved, self.released = picture, get_adjustment, moved, released
        self._grab = None
        self._start = (0.0, 0.0)
        self.pick = None          # while choosing a subject: called with the clicked point (fractions of the image)
        self.set_draw_func(self._draw)
        # on the container above, so a press that misses every handle falls through to the picture
        self.gesture = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.gesture.connect("drag-begin", self._begin)
        self.gesture.connect("drag-update", self._update)
        self.gesture.connect("drag-end", self._end)

    def _rect(self):
        p = self.picture.get_paintable()
        w, h = (p.get_intrinsic_width(), p.get_intrinsic_height()) if p else (0, 0)
        return geo.fit_rect(self.get_width(), self.get_height(), w, h)

    def _begin(self, gesture, x, y):
        if self.pick is not None:
            rect = self._rect()
            if rect[2] > 0 and rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3]:
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                pick, self.pick = self.pick, None
                pick((x - rect[0]) / rect[2], (y - rect[1]) / rect[3])
            else:
                gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        a = self.get_adjustment()
        if a is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        # the gesture sits on the overlay container; the drawing area fills it, so the coordinates agree
        if a.shape["type"] == "brush":
            # a press on the picture starts a stroke; the points keep coming from the drag
            self._grab = "paint"
            self._start = (x, y)
            local.begin_stroke(a.shape)      # a press away from the last stroke is a new spot, not a continuation
            geo.paint(a.shape, x, y, self._rect())
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.queue_draw()
            self.moved()
            return
        self._grab = geo.hit(a.shape, self._rect(), x, y)
        if self._grab is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        self._start = (x, y)
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _update(self, _g, dx, dy):
        a = self.get_adjustment()
        if a is None or self._grab is None:
            return
        if self._grab == "paint":
            if geo.paint(a.shape, self._start[0] + dx, self._start[1] + dy, self._rect()):
                self.queue_draw()
                self.moved()
            return
        shape = geo.drag(a.shape, self._grab, self._start[0] + dx, self._start[1] + dy, self._rect())
        a.shape.clear()
        a.shape.update(shape)
        self.queue_draw()
        self.moved()

    def nudge(self, dx, dy, resize=False, fine=False):
        """Move or turn the selected mask one keyboard step. False when there is nothing to move."""
        a = self.get_adjustment()
        if a is None or a.shape["type"] == "brush":
            return False
        shape = geo.nudge(a.shape, dx, dy, resize, fine)
        a.shape.clear()
        a.shape.update(shape)
        self.queue_draw()
        self.moved()
        self.released()
        return True

    def _end(self, *_a):
        if self._grab is not None:
            self._grab = None
            self.released()

    def _draw(self, _area, cr, w, h):
        a = self.get_adjustment()
        rect = self._rect()
        if a is None or rect[2] <= 0:
            return
        shape = a.shape
        hs = geo.handles(shape, rect)

        def stroke():
            cr.set_source_rgba(0, 0, 0, 0.55)
            cr.set_line_width(4)
            cr.stroke_preserve()
            cr.set_source_rgba(1, 1, 1, 0.95)
            cr.set_line_width(1.5)
            cr.stroke()

        cr.rectangle(*rect)
        cr.clip()
        if shape["type"] == "brush":
            cr.set_line_cap(1)
            cr.set_line_join(1)
            for stroke_pts in local.strokes(shape):
                pts = [(rect[0] + fx * rect[2], rect[1] + fy * rect[3]) for fx, fy in stroke_pts]
                cr.move_to(*pts[0])
                for q in pts[1:]:
                    cr.line_to(*q)
                if len(pts) == 1:
                    cr.line_to(pts[0][0] + 0.01, pts[0][1])
            cr.set_source_rgba(1.0, 0.25, 0.25, 0.35)
            cr.set_line_width(max(shape["size"] * rect[2] * 2, 2))
            cr.stroke()
            return
        if shape["type"] == "path":
            nodes = shape["nodes"]
            if len(nodes) >= 3:
                def at(fx, fy):
                    return rect[0] + fx * rect[2], rect[1] + fy * rect[3]
                cr.move_to(*at(nodes[0][0], nodes[0][1]))
                for i, nd in enumerate(nodes):
                    nxt = nodes[(i + 1) % len(nodes)]
                    cr.curve_to(*at(nd[4], nd[5]), *at(nxt[2], nxt[3]), *at(nxt[0], nxt[1]))
                cr.close_path()
                stroke()
            return
        if shape["type"] == "gradient":
            ax, ay = hs["anchor"]
            dx, dy = geo.gradient_dir(shape["rotation"])
            L = max(w, h) * 2
            cr.move_to(ax - dy * L, ay + dx * L)          # the line across the gradient
            cr.line_to(ax + dy * L, ay - dx * L)
            stroke()
            cr.move_to(ax, ay)
            cr.line_to(*hs["rotate"])
            stroke()
        else:
            cx, cy = hs["center"]
            u, _v = geo.ellipse_axes(shape["rotation"])
            unit = min(rect[2], rect[3])
            cr.save()
            cr.translate(cx, cy)
            cr.rotate(math.atan2(u[1], u[0]))
            cr.scale(max(shape["radius"][0] * unit, 1), max(shape["radius"][1] * unit, 1))
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            stroke()
        for name, (hx, hy) in hs.items():
            cr.arc(hx, hy, 6 if name in ("anchor", "center") else 5, 0, 2 * math.pi)
            cr.set_source_rgba(0.2, 0.55, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_source_rgba(1, 1, 1, 1)
            cr.set_line_width(1.5)
            cr.stroke()

"""The selected local adjustment's mask drawn on the picture, with handles to drag (the geometry is in local_overlay)."""
import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from . import local  # noqa: E402
from . import local_overlay as geo  # noqa: E402


class MaskOverlay(Gtk.DrawingArea):
    """`get_adjustment()` gives what to draw (or None); `moved()` follows each drag step, `released()` the end."""

    def __init__(self, picture, get_adjustment, moved, released, resized=lambda a: None):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.picture, self.get_adjustment, self.moved, self.released = picture, get_adjustment, moved, released
        self.resized = resized
        self._grab = None
        self._start = (0.0, 0.0)
        self.pick = None          # while choosing a subject: called with the clicked point (fractions of the image)
        self.set_draw_func(self._draw)
        # on the container above, so a press that misses every handle falls through to the picture
        self.gesture = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.gesture.connect("drag-begin", self._begin)
        self.gesture.connect("drag-update", self._update)
        self.gesture.connect("drag-end", self._end)
        # the brush's circles follow the pointer; this too sits on the container, as the overlay takes no input
        self.pointer = None
        self.motion = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.motion.connect("motion", self._moved)
        self.motion.connect("leave", self._left)

    def _rect(self):
        """Where the photo is in this overlay: the picture widget's own place (it is scrolled and larger than the
        window while zoomed), with the photo fitted inside it."""
        p = self.picture.get_paintable()
        w, h = (p.get_intrinsic_width(), p.get_intrinsic_height()) if p else (0, 0)
        ok, bounds = self.picture.compute_bounds(self)
        if not ok:
            return geo.fit_rect(self.get_width(), self.get_height(), w, h)
        fx, fy, fw, fh = geo.fit_rect(bounds.get_width(), bounds.get_height(), w, h)
        return (bounds.get_x() + fx, bounds.get_y() + fy, fw, fh)

    def _brush(self):
        """The selected adjustment when it is a brush that can be painted now, else None."""
        a = self.get_adjustment()
        return a if a is not None and a.shape["type"] == "brush" and self.pick is None else None

    def _moved(self, _c, x, y):
        was = self.pointer is not None
        self.pointer = (x, y)
        if self._brush() is not None:
            rect = self._rect()
            inside = rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3]
            if not inside:
                self.pointer = None
            self._cursor("none" if inside else None)
            self.queue_draw()
        elif was:
            self._cursor(None)
            self.queue_draw()

    def _left(self, *_a):
        self.pointer = None
        self._cursor(None)
        self.queue_draw()

    def _cursor(self, name):
        host = self.get_parent()
        if host is not None:
            host.set_cursor_from_name(name)

    def resize_brush(self, steps, feather=False):
        """The wheel over a brush: `steps` notches bigger (positive) or smaller; with `feather`, softer or harder.
        Applies to the strokes painted next. True when a brush took it."""
        a = self._brush()
        if a is None:
            return False
        if feather:
            a.shape["hardness"] = min(max(a.shape["hardness"] - 0.05 * steps, 0.0), 1.0)
        else:
            a.shape["size"] = min(max(a.shape["size"] * 1.1 ** steps, 0.005), 0.5)
        self.queue_draw()
        self.resized(a)
        return True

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
            for i, stroke_pts in enumerate(local.strokes(shape)):
                pts = [(rect[0] + fx * rect[2], rect[1] + fy * rect[3]) for fx, fy in stroke_pts]
                cr.move_to(*pts[0])
                for q in pts[1:]:
                    cr.line_to(*q)
                if len(pts) == 1:
                    cr.line_to(pts[0][0] + 0.01, pts[0][1])
                cr.set_source_rgba(1.0, 0.25, 0.25, 0.35)
                cr.set_line_width(max(local.stroke_cfg(shape, i)[0] * rect[2] * 2, 2))
                cr.stroke()
            if self.pointer is not None:
                # Lightroom's brush: the circle is the size, the outer ring is where the feathering ends
                px, py = self.pointer
                size = shape["size"] * rect[2]
                core = size * shape["hardness"]
                cr.new_path()
                for r, alpha in ((size, 0.95), (core, 0.7)):
                    if r < 1.5 or (r == core and size - core < 2):
                        continue
                    cr.arc(px, py, r, 0, 2 * math.pi)
                    cr.set_source_rgba(0, 0, 0, 0.55)
                    cr.set_line_width(3.5)
                    cr.stroke_preserve()
                    cr.set_source_rgba(1, 1, 1, alpha)
                    cr.set_line_width(1.2)
                    cr.stroke()
                cr.arc(px, py, 1.5, 0, 2 * math.pi)
                cr.set_source_rgba(1, 1, 1, 0.95)
                cr.fill()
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

"""The selected local adjustment's mask drawn on the picture, with handles to drag (the geometry is in local_overlay)."""
import math

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import local  # noqa: E402
from . import local_overlay as geo  # noqa: E402


BRUSH_PX_MIN, BRUSH_PX_MAX = 1.0, 400.0     # the brush radius on screen, in pixels
BRUSH_STEP_PX = 1.5                        # points of a stroke are at least this far apart on screen


HISTORY_JUMP_PX = 400     # a history sample further than this from the pointer is a bad reading, not motion within one frame


def history_points(hist, x, y):
    """The points of an event's motion history (see `_samples`), ending at (x, y). A history entry whose position is missing,
    not a number, exactly zero (what an unfilled axis reads as) or far from where the pointer is now is left out: it would be
    clamped to the photo's edge and draw a line from the stroke into the corner."""
    out = []
    try:
        if hist and len(hist) > 1:
            lx, ly = hist[-1].axes[Gdk.AxisUse.X], hist[-1].axes[Gdk.AxisUse.Y]
            for h in hist[:-1]:
                hx, hy = h.axes[Gdk.AxisUse.X], h.axes[Gdk.AxisUse.Y]
                if not (math.isfinite(hx) and math.isfinite(hy)) or (hx == 0.0 and hy == 0.0):
                    continue
                px, py = x + hx - lx, y + hy - ly
                if math.hypot(px - x, py - y) > HISTORY_JUMP_PX:
                    continue
                out.append((px, py))
    except (AttributeError, TypeError, IndexError, KeyError):
        out = []
    return out + [(x, y)]


class MaskOverlay(Gtk.DrawingArea):
    """`get_adjustment()` gives what to draw (or None); `moved()` follows each drag step, `released()` the end."""

    def __init__(self, picture, get_adjustment, moved, released, resized=lambda a: None):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.picture, self.get_adjustment, self.moved, self.released = picture, get_adjustment, moved, released
        self.resized = resized
        self._grab = None
        self._op = "add"
        self._start = (0.0, 0.0)
        self.pick = None          # while choosing a subject: called with the clicked point (fractions of the image)
        self.set_draw_func(self._draw)
        # on the container above, so a press that misses every handle falls through to the picture
        self.gesture = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.gesture.connect("drag-begin", self._begin)
        self.gesture.connect("drag-update", self._update)
        self.gesture.connect("drag-end", self._end)
        self.gesture.connect("cancel", self._cancelled)       # the window manager or another control took the press away
        # the brush's circles follow the pointer; this too sits on the container, as the overlay takes no input
        self.pointer = None
        self._erase = False           # Alt is held: the next stroke takes away from the mask
        self._raw = []                # the pointer's positions in the stroke being painted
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

    def _moved(self, c, x, y):
        was = self.pointer is not None
        self.pointer = (x, y)
        try:
            state = c.get_current_event_state()
            self._erase = bool(state & Gdk.ModifierType.ALT_MASK)
            if self._grab is not None and not state & Gdk.ModifierType.BUTTON1_MASK:
                self._abort()          # the button came up without GTK telling us (Alt+drag is a window move on many desktops)
        except (AttributeError, TypeError):
            pass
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
            a.shape["px"] = min(max(self.brush_px(a.shape) * 1.1 ** steps, BRUSH_PX_MIN), BRUSH_PX_MAX)
        self.queue_draw()
        self.resized(a)
        return True

    def brush_px(self, shape):
        """The brush radius in screen pixels: set by the user, the same at every zoom. A mask loaded from the library
        has only its stored size, which is turned into pixels at the zoom now."""
        if "px" not in shape:
            shape["px"] = min(max(shape["size"] * max(self._rect()[2], 1.0), BRUSH_PX_MIN), BRUSH_PX_MAX)
        return shape["px"]

    def _samples(self, gesture, x, y):
        """The pointer's positions since the last event, oldest first, ending at (x, y). GTK folds the motion of a whole
        frame into one event; its history keeps the rest, which is what makes a fast stroke smooth."""
        try:
            ev = gesture.get_last_event(None)
            hist = ev.get_history() if ev is not None else None
        except (AttributeError, TypeError):
            hist = None
        return history_points(hist, x, y)

    def _emit(self, a, points):
        """Store points along the stroke, a new stroke taking over when this one is full."""
        rect = self._rect()
        step = max(BRUSH_STEP_PX, self.brush_px(a.shape) * 0.1)
        for (qx, qy) in points:
            if geo.stroke_len(a.shape) >= geo.BRUSH_MAX:
                local.begin_stroke(a.shape, "subtract" if self._op == "subtract" else "add")
            geo.paint(a.shape, qx, qy, rect, step * 0.5)     # the curve points are about `step` apart; none is lost

    def _extend(self, a, x, y):
        """One more pointer position: the stroke follows a smooth curve through the midpoints of the positions, so a
        hand-drawn arc is an arc and not a chain of straight lines."""
        raw = self._raw
        if raw and math.hypot(x - raw[-1][0], y - raw[-1][1]) < 0.3:
            return
        raw.append((x, y))
        mid = lambda p, q: ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)   # noqa: E731
        step = max(BRUSH_STEP_PX, self.brush_px(a.shape) * 0.1)
        if len(raw) == 2:
            m = mid(raw[0], raw[1])
            self._emit(a, geo.curve(raw[0], mid(raw[0], m), m, step))      # a straight run: the control halfway keeps the spacing even
        elif len(raw) > 2:
            self._emit(a, geo.curve(mid(raw[-3], raw[-2]), raw[-2], mid(raw[-2], raw[-1]), step))
            del raw[:-3]

    def _finish(self, a):
        """The pointer came up: carry the stroke on to where it ended."""
        raw = self._raw
        if len(raw) >= 2:
            m = ((raw[-2][0] + raw[-1][0]) / 2, (raw[-2][1] + raw[-1][1]) / 2)
            self._emit(a, geo.curve(m, ((m[0] + raw[-1][0]) / 2, (m[1] + raw[-1][1]) / 2), raw[-1],
                                    max(BRUSH_STEP_PX, self.brush_px(a.shape) * 0.1)))
        self._raw = []

    def _abort(self):
        """A drag that ended without `drag-end`: close the stroke as a release would, so the next press starts clean."""
        if self._grab is None and not self._raw:
            return
        a = self.get_adjustment()
        if self._grab == "paint" and a is not None and a.shape["type"] == "brush":
            self._finish(a)
        self._raw = []
        was, self._grab = self._grab, None
        self.queue_draw()
        if was is not None:
            self.moved()
            self.released()

    def _cancelled(self, *_a):
        self._abort()

    def _begin(self, gesture, x, y):
        self._abort()                  # whatever an earlier press left behind is over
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
            try:
                alt = bool(gesture.get_current_event_state() & Gdk.ModifierType.ALT_MASK)
            except (AttributeError, TypeError):
                alt = False
            self._op = "subtract" if alt or self._erase else "add"
            rect = self._rect()
            # the radius in pixels, as set, is this fraction of the photo's width at the zoom now
            a.shape["size"] = min(max(self.brush_px(a.shape) / max(rect[2], 1.0), 0.0002), 0.5)
            local.begin_stroke(a.shape, self._op)      # a press away from the last stroke is a new spot
            self._raw = [(x, y)]
            geo.paint(a.shape, x, y, rect)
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
        if self._grab == "paint" and a.shape["type"] != "brush":
            self._abort()              # the selected mask changed under the drag
            return
        if self._grab == "paint":
            for qx, qy in self._samples(_g, self._start[0] + dx, self._start[1] + dy):
                self._extend(a, qx, qy)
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
        if self._grab == "paint":
            a = self.get_adjustment()
            if a is not None:
                self._finish(a)
                self.queue_draw()
                self.moved()
        if self._grab is not None:
            self._grab = None
            self.released()

    def _draw_brush(self, cr, a, shape, rect):
        """The painted mask as one flat red, however often strokes overlap (they are drawn opaque into a group that is then
        laid over the photo once), with the feathering as a soft edge. Strokes that erase take away from what is under
        them. With "strengthen" on, overlaps add up, and so they get darker here too."""
        cr.set_line_cap(1)
        cr.set_line_join(1)
        cr.push_group()
        live = self._raw[-1] if self._grab == "paint" and self._raw else None
        all_strokes = list(local.strokes(shape))
        for i, stroke_pts in enumerate(all_strokes):
            pts = [(rect[0] + fx * rect[2], rect[1] + fy * rect[3]) for fx, fy in stroke_pts]
            if live is not None and i == len(all_strokes) - 1:
                pts.append(live)                   # the stroke reaches the pointer without waiting for the next point
            size, hardness = local.stroke_cfg(shape, i)
            erase = local.stroke_op(shape, i) == "subtract"
            radius = max(size * rect[2], 0.75)
            core = radius * hardness
            layers = 1 if radius - core < 1.0 else min(8, int(radius - core) + 1)
            cr.set_operator(cairo.OPERATOR_DEST_OUT if erase else cairo.OPERATOR_OVER)   # erasing takes away what is below
            for k in range(layers):
                # outside in: each layer is a little narrower and the alphas make a straight fall-off from the edge
                r = radius - (radius - core) * k / layers if layers > 1 else radius
                alpha = 1.0 / (layers - k)
                if a.strengthen:
                    alpha *= 0.4
                cr.move_to(*pts[0])
                for q in pts[1:]:
                    cr.line_to(*q)
                if len(pts) == 1:
                    cr.line_to(pts[0][0] + 0.01, pts[0][1])
                cr.set_source_rgba(1.0, 0.2, 0.2, alpha)
                cr.set_line_width(max(r * 2, 1.5))
                cr.stroke()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.pop_group_to_source()
        cr.paint_with_alpha(0.45)
        if self.pointer is not None:
            px, py = self.pointer
            outer = self.brush_px(shape)                      # the same size on screen at every zoom
            inner = outer * shape["hardness"]
            cr.new_path()
            for r in (outer, inner):
                if r < 1.5 or (r == inner and outer - inner < 2):
                    continue
                cr.arc(px, py, r, 0, 2 * math.pi)
                cr.set_source_rgba(0, 0, 0, 0.55)
                cr.set_line_width(3.5)
                cr.stroke_preserve()
                cr.set_source_rgba(0.45, 0.8, 1.0, 0.95) if self._erase else cr.set_source_rgba(1, 1, 1, 0.95 if r == outer else 0.7)
                cr.set_line_width(1.2)
                if self._erase:
                    cr.set_dash([5, 3])
                cr.stroke()
                cr.set_dash([])
            cr.arc(px, py, 1.5, 0, 2 * math.pi)
            cr.set_source_rgba(1, 1, 1, 0.95)
            cr.fill()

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
            self._draw_brush(cr, a, shape, rect)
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

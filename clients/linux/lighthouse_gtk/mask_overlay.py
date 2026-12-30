"""The selected local adjustment's mask drawn on the picture, with handles to drag (the geometry is in local_overlay)."""
import math

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gdk, Gtk  # noqa: E402

from . import local  # noqa: E402
from . import local_overlay as geo  # noqa: E402
from .region_view import picture_rect  # noqa: E402


BRUSH_PX_MIN, BRUSH_PX_MAX = 1.0, 400.0     # the brush radius on screen, in pixels
BRUSH_STEP_PX = 1.5                        # points of a stroke are at least this far apart on screen


HISTORY_JUMP_PX = 400     # a history sample further than this from the pointer is a bad reading, not motion within one frame
HISTORY_BULGE_PX = 40     # and so is one this far off the way from the last position to the pointer (more on a long way)


def off_way(px, py, a, b):
    """How far (px, py) is from the straight way from `a` to `b`."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - a[0] - t * dx, py - a[1] - t * dy)


def history_points(hist, x, y, here, last=None):
    """The points of an event's motion history (see `_samples`), ending at (x, y). `here` is the event's own position, in
    the history's coordinates (the window surface's): the history holds only the positions before it. An entry whose
    position is missing, not a number, zero on either axis (what an unfilled axis reads as) or far from the pointer or
    from the way the pointer came (`last` is where it was) is left out: it would be clamped to the photo's edge and draw
    a line from the stroke to the edge or into the corner."""
    out = []
    try:
        for h in hist or ():
            hx, hy = h.axes[Gdk.AxisUse.X], h.axes[Gdk.AxisUse.Y]
            if not (math.isfinite(hx) and math.isfinite(hy)) or hx == 0.0 or hy == 0.0:
                continue
            px, py = x + hx - here[0], y + hy - here[1]
            if math.hypot(px - x, py - y) > HISTORY_JUMP_PX:
                continue
            if last and off_way(px, py, last, (x, y)) > max(HISTORY_BULGE_PX, 0.6 * math.hypot(x - last[0], y - last[1])):
                continue
            out.append((px, py))
    except (AttributeError, TypeError, IndexError, KeyError):
        out = []
    return out + [(x, y)]


def outside(rect, x, y):
    """How far (x, y) is outside `rect`, in pixels; 0 inside."""
    return math.hypot(max(rect[0] - x, 0.0, x - rect[0] - rect[2]), max(rect[1] - y, 0.0, y - rect[1] - rect[3]))


PEEK_MS = 700       # how long after a slider last moved the red comes back


class MaskOverlay(Gtk.DrawingArea):
    """`get_adjustment()` gives what to draw (or None); `moved()` follows each drag step, `released()` the end."""

    def __init__(self, picture, get_adjustment, moved, released, resized=lambda a: None):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.picture, self.get_adjustment, self.moved, self.released = picture, get_adjustment, moved, released
        self.resized = resized
        self.peeking = False      # the red is away while a slider is moved, to show what the slider does
        self._peek_id = 0
        self._grab = None
        self._op = "add"
        self._start = (0.0, 0.0)
        self.pick = None          # while choosing a subject: called with the clicked point (fractions of the image)
        self.hover = None         # and with the point the pointer is over, or None when it is off the photo
        self.outline = None       # the nodes of what a click there would select
        self.set_draw_func(self._draw)
        self.matte = lambda a: None     # the editor's: a selection as a picture to lay over the photo
        # on the container above, so a press that misses every handle falls through to the picture
        self.gesture = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.gesture.connect("drag-begin", self._begin)
        self.gesture.connect("drag-update", self._update)
        self.gesture.connect("drag-end", self._end)
        self.gesture.connect("cancel", self._cancelled)       # the window manager or another control took the press away
        # the brush's circles follow the pointer; this too sits on the container, as the overlay takes no input
        self.pointer = None
        self._hidden = False          # the mouse pointer is hidden
        self._erase = False           # Alt is held: the next stroke takes away from the mask
        self._raw = []                # the pointer's positions in the stroke being painted
        self._gap = False             # the pointer left the photo: the next point on it starts a new stroke
        self._cache = {}              # the painted mask as pictures, so a redraw does not stroke every point again
        self.motion = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.motion.connect("motion", self._moved)
        self.motion.connect("leave", self._left)

    def _rect(self):
        """Where the photo is in this overlay: the picture widget's own place (it is scrolled and larger than the
        window while zoomed), with the photo fitted inside it."""
        return picture_rect(self, self.picture)

    def peek(self, held=lambda: False):
        """Take the red off the photo until no slider has moved for a moment and `held()` is no longer true."""
        def back():
            if held():
                return True
            self._peek_id, self.peeking = 0, False
            self.queue_draw()
            return False
        if self._peek_id:
            GLib.source_remove(self._peek_id)
        self._peek_id = GLib.timeout_add(PEEK_MS, back)
        self.peeking = True
        self.queue_draw()

    def _brush(self):
        """The selected adjustment when it is a brush that can be painted now, else None."""
        a = self.get_adjustment()
        return a if a is not None and a.shape["type"] == "brush" and self.pick is None else None

    def _moved(self, c, x, y):
        was = self.pointer is not None
        self.pointer = (x, y)
        if self.pick is not None and self.hover is not None:
            rect = self._rect()
            if rect[2] > 0 and rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3]:
                self.hover(((x - rect[0]) / rect[2], (y - rect[1]) / rect[3]))
            else:
                self.hover(None)
        try:
            state = c.get_current_event_state()
            self._erase = bool(state & Gdk.ModifierType.ALT_MASK)
            if self._grab is not None and not state & Gdk.ModifierType.BUTTON1_MASK:
                self._abort()          # the button came up without GTK telling us (Alt+drag is a window move on many desktops)
        except (AttributeError, TypeError):
            pass
        if self._brush() is not None:
            rect = self._rect()
            # the circle stands in for the mouse over the photo, and for the whole of a stroke that runs off it
            inside = self._grab == "paint" or (rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3])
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
        # the widget under the pointer decides: the picture too, or a zoomed photo's hand would stay over the circle
        for widget in (self.get_parent(), self.picture):
            if widget is not None and (name or self._hidden):
                widget.set_cursor_from_name(name)
        self._hidden = name is not None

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

    def dragging(self):
        """True while a press is painting or moving the mask."""
        return self._grab is not None

    def _unit(self):
        """What the brush's `size` is a fraction of: the photo's shorter side, as the engine reads it."""
        rect = self._rect()
        return max(min(rect[2], rect[3]), 1.0)

    def brush_px(self, shape):
        """The brush radius in screen pixels: set by the user, the same at every zoom. A mask loaded from the library
        has only its stored size, which is turned into pixels at the zoom now."""
        if "px" not in shape:
            if self._unit() <= 1.0:        # the photo has no place on screen yet: a size worked out now would be one pixel
                return 30.0
            shape["px"] = min(max(shape["size"] * self._unit(), BRUSH_PX_MIN), BRUSH_PX_MAX)
        return shape["px"]

    def _samples(self, gesture, x, y):
        """The pointer's positions since the last event, oldest first, ending at (x, y). GTK folds the motion of a whole
        frame into one event; its history keeps the rest, which is what makes a fast stroke smooth."""
        try:
            ev = gesture.get_last_event(None)
            ok, ex, ey = ev.get_position()
            hist = ev.get_history() if ok else None
        except (AttributeError, TypeError, ValueError):
            hist, ex, ey = None, 0.0, 0.0
        return history_points(hist, x, y, (ex, ey), self._raw[-1] if self._raw else None)

    def _emit(self, a, points):
        """Store points along the stroke, a new stroke taking over when this one is full."""
        rect = self._rect()
        step = max(BRUSH_STEP_PX, self.brush_px(a.shape) * 0.1)
        for (qx, qy) in points:
            # well off the photo nothing is painted; clamping those points to the edge would draw a line along it
            if outside(rect, qx, qy) > self.brush_px(a.shape):
                self._gap = True
                continue
            if self._gap:
                self._gap = False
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
        if was not in (None, "paint"):
            self._cursor(None)
        self.queue_draw()
        if was is not None:
            self.moved()
            self.released()

    def finish(self):
        """End a drag in progress, as letting go would."""
        self._abort()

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
            if outside(self._rect(), x, y) > self.brush_px(a.shape):
                gesture.set_state(Gtk.EventSequenceState.DENIED)
                return
            self._gap = False
            self._grab = "paint"
            self._start = (x, y)
            try:
                alt = bool(gesture.get_current_event_state() & Gdk.ModifierType.ALT_MASK)
            except (AttributeError, TypeError):
                alt = False
            self._op = "subtract" if (alt or self._erase) and not getattr(a, "adds_only", False) else "add"
            rect = self._rect()
            # the radius in pixels, as set, is this fraction of the photo's width at the zoom now
            a.shape["size"] = min(max(self.brush_px(a.shape) / self._unit(), 0.0002), 0.5)
            local.begin_stroke(a.shape, self._op)      # a press away from the last stroke is a new spot
            self._raw = [(x, y)]
            geo.paint(a.shape, x, y, rect)
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.queue_draw()
            self.moved()
            return
        self._grab = geo.hit(a.shape, self._rect(), x, y)
        if self._grab is None and geo.unplaced(a.shape) and outside(self._rect(), x, y) <= 0:
            self._grab = "draw"
        if self._grab is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        self._cursor("none")          # what is being dragged is what to watch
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
        to = self._start[0] + dx, self._start[1] + dy
        shape = geo.draw_out(a.shape, *self._start, *to, self._rect()) if self._grab == "draw" \
            else geo.drag(a.shape, self._grab, *to, self._rect())
        a.shape.clear()
        a.shape.update(shape)
        self.queue_draw()
        self.moved()

    def nudge(self, dx, dy, resize=False, fine=False):
        """Move or turn the selected mask one keyboard step. False when there is nothing to move."""
        a = self.get_adjustment()
        if a is None or a.shape["type"] in ("brush", "luminance", "color"):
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
            if self._grab != "paint":
                self._cursor(None)
            self._grab = None
            self.released()

    def _paint_stroke(self, cr, a, shape, i, pts, rect, scale):
        """One stroke into `cr`, whose pixels are `scale` of the screen's."""
        size, hardness = local.stroke_cfg(shape, i)
        erase = local.stroke_op(shape, i) == "subtract"
        radius = max(size * min(rect[2], rect[3]), 0.75)
        core = radius * hardness
        soft = (radius - core) * scale
        layers = 1 if soft < 1.0 else min(8, int(soft) + 1)
        # points much closer together than the brush is wide change nothing to see and cost the most to stroke
        gap = max(radius * 0.12, 1.0 / scale)
        thin = [pts[0]]
        for q in pts[1:-1]:
            if math.hypot(q[0] - thin[-1][0], q[1] - thin[-1][1]) >= gap:
                thin.append(q)
        thin.append(pts[-1] if len(pts) > 1 else (pts[0][0] + 0.01, pts[0][1]))
        cr.set_operator(cairo.OPERATOR_DEST_OUT if erase else cairo.OPERATOR_OVER)   # erasing takes away what is below
        cr.new_path()
        cr.move_to(*thin[0])
        for q in thin[1:]:
            cr.line_to(*q)
        path = cr.copy_path()
        for k in range(layers):
            # outside in: each layer is a little narrower and the alphas make a straight fall-off from the edge
            r = radius - (radius - core) * k / layers if layers > 1 else radius
            alpha = 1.0 / (layers - k)
            if a.strengthen:
                alpha *= 0.4
            cr.new_path()
            cr.append_path(path)
            cr.set_source_rgba(1.0, 0.2, 0.2, alpha)
            cr.set_line_width(max(r * 2, 1.5))
            cr.stroke()

    def _painted(self, a, shape, rect, view):
        """The mask over `view` (the part of the photo on screen) as a picture at reduced scale, and that scale. The
        finished strokes are kept from one redraw to the next; only the last one is drawn again when it grows."""
        strokes = list(local.strokes(shape))
        cfg = [local.stroke_cfg(shape, i) + (local.stroke_op(shape, i),) for i in range(len(strokes))]
        unit = min(rect[2], rect[3])
        smallest = min([max(c[0] * unit, 1.0) for c in cfg] or [1.0])
        scale = min(1.0, max(0.2, 10.0 / smallest), 900.0 / max(view[2], view[3], 1.0))
        width, height = max(int(view[2] * scale) + 1, 1), max(int(view[3] * scale) + 1, 1)
        place = (tuple(round(v, 1) for v in rect), tuple(round(v, 1) for v in view), scale, a.strengthen)

        def key(n):
            return place + tuple((len(strokes[i]), cfg[i], tuple(strokes[i][0]), tuple(strokes[i][-1])) for i in range(n))

        def canvas(under):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
            cr = cairo.Context(surface)
            if under is not None:
                cr.set_source_surface(under, 0, 0)
                cr.paint()
            cr.scale(scale, scale)
            cr.translate(-view[0], -view[1])
            cr.set_line_cap(1)
            cr.set_line_join(1)
            return surface, cr

        def screen(i):
            return [(rect[0] + fx * rect[2], rect[1] + fy * rect[3]) for fx, fy in strokes[i]]

        live = self._raw[-1] if self._grab == "paint" and self._raw and not self._gap else None
        whole = key(len(strokes)) + (live,)
        if self._cache.get("whole", (None,))[0] == whole:
            return self._cache["whole"][1], scale
        last = len(strokes) - 1
        under = key(max(last, 0))
        if self._cache.get("under", (None,))[0] != under:
            have = self._cache.get("under")
            start, below = 0, None
            # one more stroke was finished since: add it to what is there instead of drawing all of them again
            if have and last > 0 and have[0] == key(last - 1):
                start, below = last - 1, have[1]
            surface, cr = canvas(below)
            for i in range(start, max(last, 0)):
                self._paint_stroke(cr, a, shape, i, screen(i), rect, scale)
            self._cache["under"] = (under, surface)
        surface, cr = canvas(self._cache["under"][1])
        if last >= 0:
            pts = screen(last)
            if live is not None:
                pts.append(live)                   # the stroke reaches the pointer without waiting for the next point
            self._paint_stroke(cr, a, shape, last, pts, rect, scale)
        self._cache["whole"] = (whole, surface)
        return surface, scale

    def _draw_brush(self, cr, a, shape, rect):
        """The painted mask as one flat red, however often strokes overlap (they are drawn opaque into a picture that is
        then laid over the photo once), with the feathering as a soft edge. Strokes that erase take away from what is
        under them. With "strengthen" on, overlaps add up, and so they get darker here too."""
        cr.set_line_cap(1)
        cr.set_line_join(1)
        x0, y0, x1, y1 = cr.clip_extents()
        view = (x0, y0, x1 - x0, y1 - y0)
        if view[2] > 0 and view[3] > 0 and shape.get("points") and not self.peeking:
            surface, scale = self._painted(a, shape, rect, view)
            cr.save()
            cr.translate(view[0], view[1])
            cr.scale(1 / scale, 1 / scale)
            cr.set_source_surface(surface, 0, 0)
            cr.paint_with_alpha(0.45)
            cr.restore()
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

    def _draw_outline(self, cr, rect):
        def at(fx, fy):
            return rect[0] + fx * rect[2], rect[1] + fy * rect[3]
        cr.save()
        cr.rectangle(*rect)
        cr.clip()
        nodes = self.outline
        cr.move_to(*at(nodes[0][0], nodes[0][1]))
        for i, nd in enumerate(nodes):
            nxt = nodes[(i + 1) % len(nodes)]
            cr.curve_to(*at(nd[4], nd[5]), *at(nxt[2], nxt[3]), *at(nxt[0], nxt[1]))
        cr.close_path()
        cr.set_source_rgba(1, 0.2, 0.2, 0.25)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.set_line_width(1.5)
        cr.stroke()
        cr.restore()

    def _draw(self, _area, cr, w, h):
        a = self.get_adjustment()
        rect = self._rect()
        if rect[2] <= 0:
            return
        if self.pick is not None and self.outline:
            self._draw_outline(cr, rect)
        if a is None:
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
        if shape["type"] in ("luminance", "color"):
            return          # a range has no outline: the picture shows what it selects
        if shape["type"] == "raster":
            surface = None if self.peeking else self.matte(a)
            if surface is not None:
                cr.save()
                cr.translate(rect[0], rect[1])
                cr.scale(rect[2] / surface.get_width(), rect[3] / surface.get_height())
                cr.set_source_surface(surface, 0, 0)
                cr.paint_with_alpha(0.45)
                cr.restore()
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

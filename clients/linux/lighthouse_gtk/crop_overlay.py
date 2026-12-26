"""The crop frame drawn over the picture, to be dragged the way Lightroom's is: pull a corner or an edge, drag inside to
move it, or drag outside to draw a new one. The part outside is dimmed and a rule-of-thirds grid shows inside."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import local_overlay as geo  # noqa: E402
from . import prefs  # noqa: E402
from .cropmath import MIN_SIDE, OVERLAYS, crop_drag, crop_hit, level_turn, overlay_lines  # noqa: E402

GRAB = 12      # pixels within which a press takes a handle
GUIDES = 14    # squares along the longer side while the photo is being straightened
GUIDE_MS = 1500


class CropOverlay(Gtk.DrawingArea):
    """`active()` says whether the tool is open; `get_rect()` and `set_rect(rect)` read and write the frame (fractions of the
    picture); `get_shape()` is the shape to keep or None; `begin()` and `end()` bracket a drag."""

    def __init__(self, picture, active, get_rect, set_rect, get_shape, begin, end, over_controls=lambda x, y: False):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.picture, self.active, self.get_rect, self.set_rect = picture, active, get_rect, set_rect
        self.get_shape, self.begin, self.end = get_shape, begin, end
        self.window = lambda shown: (0.0, 0.0, 1.0, 1.0)     # where the frame's 0..1 lies in the picture shown
        self.over_controls = over_controls     # a press on the tool's own buttons is theirs, not a drag of the frame
        self._held = None
        self.guide = prefs.get("crop_guide") if prefs.get("crop_guide") in OVERLAYS else OVERLAYS[0]
        self.straightening = 0                 # the timer that takes the guide lines away again
        self.on_level = None                   # set while the next drag draws a line to level by
        self.level_line = None
        self.set_draw_func(self._draw)
        # while straightening, the picture changes shape under the frame
        picture.connect("notify::paintable", lambda *_a: self.queue_draw())
        self.gesture = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.gesture.connect("drag-begin", self._begin)
        self.gesture.connect("drag-update", self._update)
        self.gesture.connect("drag-end", self._end)

    def next_guide(self):
        self.guide = OVERLAYS[(OVERLAYS.index(self.guide) + 1) % len(OVERLAYS)]
        prefs.put("crop_guide", self.guide)
        self.queue_draw()
        return self.guide

    def straighten(self):
        """Show a grid to level the horizon against, until the angle has been left alone for a moment."""
        if self.straightening:
            GLib.source_remove(self.straightening)
        self.straightening = GLib.timeout_add(GUIDE_MS, self._straightened)
        self.queue_draw()

    def _straightened(self):
        self.straightening = 0
        self.queue_draw()
        return GLib.SOURCE_REMOVE

    def _guides(self, cr, x, y, w, h):
        """Square cells across the box, centred, each line light on dark so that it shows on any sky."""
        cell = max(w, h) / GUIDES
        xs = [x + w / 2 + i * cell for i in range(-GUIDES, GUIDES + 1) if abs(i * cell) < w / 2]
        ys = [y + h / 2 + i * cell for i in range(-GUIDES, GUIDES + 1) if abs(i * cell) < h / 2]
        for width, rgba in ((2.0, (0, 0, 0, 0.35)), (0.8, (1, 1, 1, 0.75))):
            cr.set_line_width(width)
            cr.set_source_rgba(*rgba)
            for gx in xs:
                cr.move_to(gx, y)
                cr.line_to(gx, y + h)
            for gy in ys:
                cr.move_to(x, gy)
                cr.line_to(x + w, gy)
            cr.stroke()

    def _image_rect(self):
        """Where the frame can go: the whole picture, or while straightening the part of it that has no empty corners."""
        x, y, w, h = self._shown_rect()
        if w <= 0 or h <= 0 or not self.active():
            return (x, y, w, h)
        l, t, fw, fh = self.window(w / h)
        return (x + l * w, y + t * h, fw * w, fh * h)

    def _shown_rect(self):
        p = self.picture.get_paintable()
        w, h = (p.get_intrinsic_width(), p.get_intrinsic_height()) if p else (0, 0)
        ok, box = self.picture.compute_bounds(self)       # it has a margin while cropping, for the handles
        if not ok:
            return geo.fit_rect(self.get_width(), self.get_height(), w, h)
        x, y, fw, fh = geo.fit_rect(box.get_width(), box.get_height(), w, h)
        return (box.get_x() + x, box.get_y() + y, fw, fh)

    def _unit(self, rect, x, y):
        return (min(max((x - rect[0]) / rect[2], 0.0), 1.0), min(max((y - rect[1]) / rect[3], 0.0), 1.0))

    def _begin(self, gesture, x, y):
        rect = self._image_rect()
        if not self.active() or rect[2] <= 0 or self.over_controls(x, y):
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if self.on_level:
            self.level_line = (x, y, x, y)
            return
        start = self._unit(rect, x, y)
        cur = self.get_rect()
        handle = crop_hit(cur, start, GRAB / max(min(rect[2], rect[3]), 1.0))
        self.begin()
        if handle is None:
            # outside the frame: a new one grows from here
            cur = (start[0], start[1], min(start[0] + MIN_SIDE, 1.0), min(start[1] + MIN_SIDE, 1.0))
            handle = "bottomright"
        self._held = (handle, cur, start, (x, y))

    def _update(self, _gesture, dx, dy):
        if self.level_line:
            x0, y0 = self.level_line[:2]
            self.level_line = (x0, y0, x0 + dx, y0 + dy)
            self.queue_draw()
            return
        if self._held is None:
            return
        handle, start_rect, start, (x0, y0) = self._held
        rect = self._image_rect()
        now = self._unit(rect, x0 + dx, y0 + dy)
        self.set_rect(crop_drag(start_rect, handle, start, now, self.get_shape()))
        self.queue_draw()

    def _end(self, *_a):
        if self.level_line:
            x0, y0, x1, y1 = self.level_line
            turn = level_turn(x1 - x0, y1 - y0)
            done, self.level_line = self.on_level, None
            if turn is not None and done:
                self.on_level = None
                done(turn)
            self.queue_draw()
            return
        if self._held is not None:
            self._held = None
            self.end()

    def _draw(self, _area, cr, width, height):
        rect = self._image_rect()
        if rect[2] <= 0:
            return
        if not self.active():
            if self.straightening:      # the panel's Angle, with the crop tool shut
                self._guides(cr, *rect)
            return
        l, t, r, b = self.get_rect()
        fx, fy = rect[0] + l * rect[2], rect[1] + t * rect[3]
        fw, fh = (r - l) * rect[2], (b - t) * rect[3]
        # the part outside the frame is dimmed, lightly enough to see what is being cut off
        cr.set_source_rgba(0, 0, 0, 0.4)
        cr.rectangle(*self._shown_rect())
        cr.rectangle(fx, fy, fw, fh)
        cr.set_fill_rule(1)       # even-odd
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 1)
        cr.set_line_width(1.5)
        cr.rectangle(fx, fy, fw, fh)
        cr.stroke()
        if self.straightening:
            self._guides(cr, fx, fy, fw, fh)
        cr.set_source_rgba(1, 1, 1, 0.45)
        cr.set_line_width(0.75)
        for x1, y1, x2, y2 in overlay_lines(self.guide, fx, fy, fw, fh):
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
        cr.stroke()
        if self.level_line:
            x0, y0, x1, y1 = self.level_line
            for width, rgba in ((3.0, (0, 0, 0, 0.5)), (1.2, (1, 1, 0.3, 1))):
                cr.set_line_width(width)
                cr.set_source_rgba(*rgba)
                cr.move_to(x0, y0)
                cr.line_to(x1, y1)
                cr.stroke()
        points = [(fx, fy, 11), (fx + fw / 2, fy, 8), (fx + fw, fy, 11), (fx + fw, fy + fh / 2, 8),
                  (fx + fw, fy + fh, 11), (fx + fw / 2, fy + fh, 8), (fx, fy + fh, 11), (fx, fy + fh / 2, 8)]
        for hx, hy, s in points:
            cr.rectangle(hx - s / 2, hy - s / 2, s, s)
            cr.set_source_rgba(1, 1, 1, 1)
            cr.fill_preserve()
            cr.set_source_rgba(0, 0, 0, 0.5)
            cr.set_line_width(0.75)
            cr.stroke()

"""The Tone curve section of the editor panel: a curve you drag, click to add a node, double-click to remove."""
import gi

gi.require_version("Gtk", "4.0")
import math  # noqa: E402

import cairo  # noqa: E402
from gi.repository import Gtk  # noqa: E402

from . import curve  # noqa: E402


class CurvePanel(Gtk.Box):
    """`changed()` is called after any edit; the editor then previews and saves `nodes` and `kind`."""

    def __init__(self, changed):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=10)
        self.changed = changed
        self.nodes = [list(p) for p in curve.IDENTITY]
        self.kind = "monotone"
        self.active = False            # the linked curve is on in the image's history
        self.active_channels = False   # so is the red, green and blue one
        self.channel = "rgb"
        self.store = {c: ([list(p) for p in curve.IDENTITY], "monotone") for c in curve.CHANNELS}
        self._grab = None
        self._quiet = False
        self.hist = None               # drawn behind the curve
        self.area = Gtk.DrawingArea(content_width=240, content_height=240, hexpand=True, css_classes=["card"])
        self.area.set_draw_func(self._draw)
        self.area.set_focusable(True)
        self.area.update_property([Gtk.AccessibleProperty.LABEL],
                                  ["Tone curve. Drag a point to move it, click to add one, double-click a point to remove it"])
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", lambda *_a: setattr(self, "_grab", None))
        self.area.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("pressed", self._pressed)
        self.area.add_controller(click)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.area.add_controller(keys)
        self.append(self.area)
        self.channel_dd = Gtk.DropDown.new_from_strings(["RGB", "Red", "Green", "Blue"])
        self.channel_dd.set_tooltip_text("Edit the combined curve, or one color channel's")
        self.channel_dd.connect("notify::selected", self._channel_changed)
        self.insert_child_after(self.channel_dd, None)
        row = Gtk.Box(spacing=8)
        self.type_dd = Gtk.DropDown.new_from_strings([label for _k, label in curve.TYPES])
        self.type_dd.connect("notify::selected", self._type_changed)
        reset = Gtk.Button(label="Reset curve", css_classes=["flat"])
        reset.connect("clicked", lambda _b: self.set_curve(curve.IDENTITY, "monotone", notify=True))
        row.append(self.type_dd)
        row.append(reset)
        self.append(row)

    def _save_shown(self):
        self.store[self.channel] = ([list(p) for p in self.nodes], self.kind)

    def set_channels(self, store):
        """Load the red, green and blue curves (from the image's history); the linked one is set with set_curve."""
        self._save_shown()
        for c in curve.CHANNELS[1:]:
            self.store[c] = store[c]
        self._show(self.channel)

    def _channel_changed(self, dd, _p):
        self._save_shown()
        self._show(curve.CHANNELS[dd.get_selected()])
        self._grab = None

    def _show(self, channel):
        self.channel = channel
        nodes, kind = self.store[channel]
        self.nodes = [list(p) for p in nodes]
        self.kind = kind
        keys = [k for k, _l in curve.TYPES]
        self.type_dd.set_selected(keys.index(kind) if kind in keys else 0)
        self.area.queue_draw()

    def set_linked(self, nodes, kind):
        """Load the combined curve (from the image's history), whichever channel is on screen."""
        self.store["rgb"] = ([list(p) for p in nodes], kind)
        if self.channel == "rgb":
            self._show("rgb")

    def curves(self):
        """Every channel's (nodes, kind), the one on screen included."""
        self._save_shown()
        return dict(self.store)

    def set_curve(self, nodes, kind, notify=False):
        self.nodes = [list(p) for p in nodes]
        self.kind = kind
        keys = [k for k, _l in curve.TYPES]
        self.type_dd.set_selected(keys.index(kind) if kind in keys else 0)
        self.area.queue_draw()
        if notify:
            self.changed()

    def _type_changed(self, dd, _p):
        if self._quiet:
            return
        self.kind = curve.TYPES[dd.get_selected()][0]
        if not curve.is_identity(self.nodes):
            self.changed()

    # -- geometry: the plot fills the area, y up ------------------------
    def _to_curve(self, px, py):
        w, h = self.area.get_width(), self.area.get_height()
        return px / max(w, 1), 1 - py / max(h, 1)

    def _begin(self, _g, x, y):
        cx, cy = self._to_curve(x, y)
        self._start = (x, y)
        i = curve.nearest(self.nodes, cx, cy)
        if i is None:
            self.nodes, i = curve.add(self.nodes, cx, cy)
            if i is not None:
                self.changed()
        self._grab = i
        self.area.grab_focus()
        self.area.queue_draw()

    def _update(self, _g, dx, dy):
        if self._grab is None:
            return
        cx, cy = self._to_curve(self._start[0] + dx, self._start[1] + dy)
        self.nodes = curve.move(self.nodes, self._grab, cx, cy)
        self.area.queue_draw()
        self.changed()

    def _pressed(self, _g, n_press, x, y):
        if n_press == 2:
            i = curve.nearest(self.nodes, *self._to_curve(x, y))
            if i is not None:
                self.nodes = curve.remove(self.nodes, i)
                self._grab = None
                self.area.queue_draw()
                self.changed()

    def _key(self, _c, keyval, _code, _state):
        """Arrow keys nudge the last-touched node, so the curve is usable without a pointer."""
        from gi.repository import Gdk
        if self._grab is None:
            self._grab = len(self.nodes) // 2
        step = 0.01
        dx = {Gdk.KEY_Left: -step, Gdk.KEY_Right: step}.get(keyval, 0)
        dy = {Gdk.KEY_Up: step, Gdk.KEY_Down: -step}.get(keyval, 0)
        if keyval == Gdk.KEY_Tab or not (dx or dy):
            return False
        p = self.nodes[self._grab]
        self.nodes = curve.move(self.nodes, self._grab, p[0] + dx, p[1] + dy)
        self.area.queue_draw()
        self.changed()
        return True

    def set_histogram(self, hist):
        self.hist = hist
        self.area.queue_draw()

    def _draw(self, _area, cr, w, h):
        # a dark ground of its own, in both themes: the lines on it are light
        r = 9
        for x, y, start in ((w - r, r, -math.pi / 2), (w - r, h - r, 0), (r, h - r, math.pi / 2), (r, r, math.pi)):
            cr.arc(x, y, r, start, start + math.pi / 2)
        cr.close_path()
        cr.set_source_rgb(0.13, 0.13, 0.14)
        cr.fill()
        if self.hist is not None:
            shown = {c: getattr(self.hist, c) for c in ("red", "green", "blue")}
            if self.channel in shown:
                shown = {self.channel: shown[self.channel]}
            peak = max(max(c[1:255]) for c in shown.values()) or self.hist.max_count or 1
            cr.set_operator(cairo.OPERATOR_ADD)
            for name, counts in shown.items():
                cr.move_to(0, h)
                for i, c in enumerate(counts):
                    cr.line_to(i * w / 255, h - min(1.0, c / peak) * (h - 4))
                cr.line_to(w, h)
                cr.close_path()
                cr.set_source_rgba(*{"red": (0.95, 0.2, 0.2), "green": (0.2, 0.8, 0.3), "blue": (0.25, 0.4, 1.0)}[name], 0.3)
                cr.fill()
            cr.set_operator(cairo.OPERATOR_OVER)
        cr.set_source_rgba(1, 1, 1, 0.12)
        cr.set_line_width(1)
        for k in range(1, 4):
            cr.move_to(w * k / 4, 0); cr.line_to(w * k / 4, h)
            cr.move_to(0, h * k / 4); cr.line_to(w, h * k / 4)
        cr.stroke()
        cr.set_source_rgba(1, 1, 1, 0.25)            # the identity line
        cr.move_to(0, h); cr.line_to(w, 0)
        cr.stroke()
        tint = {"red": (1, 0.35, 0.35), "green": (0.4, 0.9, 0.4), "blue": (0.45, 0.6, 1)}.get(self.channel, (1, 1, 1))
        cr.set_source_rgba(*tint, 0.95)
        cr.set_line_width(2)
        for k, (x, y) in enumerate(curve.sample(self.nodes)):
            (cr.move_to if k == 0 else cr.line_to)(x * w, (1 - y) * h)
        cr.stroke()
        for i, (x, y) in enumerate(self.nodes):
            cr.arc(x * w, (1 - y) * h, 5 if i != self._grab else 7, 0, 6.2832)
            cr.set_source_rgba(0.2, 0.55, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_source_rgba(1, 1, 1, 1)
            cr.set_line_width(1.5)
            cr.stroke()

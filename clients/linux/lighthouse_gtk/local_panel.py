"""The Local adjustments section of the editor panel: gradients and radial masks with a few sliders each."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import local  # noqa: E402
from . import local_overlay as geo  # noqa: E402
from . import scalekeys  # noqa: E402
from . import wheel  # noqa: E402
from .centered_scale import CenteredScale  # noqa: E402
from .develop import track_class  # noqa: E402


PART_NAMES = {"gradient": "Linear gradient", "ellipse": "Radial", "brush": "Brush", "path": "Outline", "raster": "Selection",
              "luminance": "Luminance range", "color": "Color range", "subject": "Subject", "sky": "Sky"}
PART_SIGNS = {"add": "Plus", "subtract": "Without", "intersect": "Only inside"}


def title_of(a):
    """What the mask's card is headed, also said to a tablet."""
    return {"gradient": "Linear gradient %d", "ellipse": "Radial %d", "brush": "Brush %d", "path": "Subject %d",
            "raster": "Selection %d", "luminance": "Luminance range %d", "color": "Color range %d"}[a.kind] % a.k


def _row(label, lo, hi, step, value, on_change, decimals=0, unit="", neutral=None, key=None):
    """A labelled slider; `on_change(value)` is called when the user moves it."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    head = Gtk.Box()
    shown = Gtk.Label(xalign=1, css_classes=["dim-label", "numeric"])
    head.append(Gtk.Label(label=label, xalign=0, hexpand=True))
    head.append(shown)
    adj = Gtk.Adjustment(value=value, lower=lo, upper=hi, step_increment=step, page_increment=step * 10)
    look = {"orientation": Gtk.Orientation.HORIZONTAL, "adjustment": adj, "draw_value": False, "hexpand": True}
    from_left = lo >= 0 and neutral in (None, lo)
    plain = from_left or track_class(key)
    scale = Gtk.Scale(has_origin=from_left, **look) if plain else CenteredScale(neutral or 0, **look)
    if track_class(key):
        scale.add_css_class(track_class(key))
    if not scale.get_has_origin():
        scale.add_mark(neutral or 0, Gtk.PositionType.BOTTOM, None)
    scale.update_property([Gtk.AccessibleProperty.LABEL], [label])
    scalekeys.attach(scale)
    wheel.ignore(scale)

    def moved(s):
        v = s.get_value()
        shown.set_text(("%+.*f" % (decimals, v) if lo < 0 < hi else "%.*f" % (decimals, v)) + unit)
        if not getattr(box, "quiet", False):      # set from outside: the number follows, nothing is changed
            on_change(v)
    scale.connect("value-changed", moved)
    shown.set_text(("%+.*f" % (decimals, value) if lo < 0 < hi else "%.*f" % (decimals, value)) + unit)
    box.append(head)
    box.append(scale)
    box.scale = scale
    return box


class LocalPanel(Gtk.Box):
    """`changed()` is called after any edit; the editor then previews and saves `adjustments`."""

    def __init__(self, changed, selected=None, subject=None):
        """`selected()` is called when another adjustment becomes the one drawn on the picture."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8, margin_bottom=10)
        self.changed = changed
        self.on_adjusting = lambda: None     # a slider that changes what the mask does is being moved
        self.held = False                    # the mouse or a finger is down on one
        self.on_selected = selected or (lambda: None)
        self.on_added = lambda: None     # called when the user adds a mask, so the editor can open masking
        self._brush_rows = {}            # id(adjustment) -> {"size": row, "hardness": row}
        self.on_subject = subject
        self.selected = None             # the adjustment whose mask is drawn on the picture
        self.erasing = False             # the brush takes away from the selected mask
        self.part = None                 # the shape combined with the selected mask that the picture shows instead
        self._into = None                # (adjustment, op) the next selection the AI finds is combined with
        self.pick_color = lambda done: None     # ask for a click on the photo: done(r, g, b)
        self.adjustments = []
        self.cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        def group(title, buttons):
            self.append(Gtk.Label(label=title, xalign=0, css_classes=["caption-heading", "dim-label"], margin_top=4))
            grid = Gtk.Grid(column_spacing=6, column_homogeneous=True)
            for i, b in enumerate(buttons):
                grid.attach(b, i, 0, 1, 1)
            self.append(grid)

        def adder(kind, label):
            # one row per group: the title above already says "range"
            short = {"gradient": "Linear", "luminance": "Luminance", "color": "Color"}.get(kind, label)
            b = Gtk.Button(label=short, tooltip_text="Add a mask: " + label.lower(), css_classes=["mask-add"])
            b.update_property([Gtk.AccessibleProperty.LABEL], ["Add " + label.lower()])
            b.connect("clicked", lambda _b: self._add(kind))
            return b
        if subject:
            finders = []
            for label, what, tip in (
                    ("Subject", "subject", "Click the subject and Lighthouse outlines it (runs on this computer)"),
                    ("Sky", "sky", "Lighthouse finds the sky and outlines it (runs on this computer)"),
                    ("Background", "background", "Click the subject; the adjustment applies to everything else")):
                b = Gtk.Button(label=label, tooltip_text=tip, css_classes=["mask-add"])
                b.update_property([Gtk.AccessibleProperty.LABEL], ["Select " + label.lower()])
                b.connect("clicked", lambda _b, what=what: self._find(what))
                finders.append(b)
            group("Find for me", finders)
        group("Draw", [adder(k, label) for k, label in local.KINDS if k not in local.RANGE_KINDS])
        group("By range", [adder(k, label) for k, label in local.KINDS if k in local.RANGE_KINDS])
        self.append(self.cards)

    def set_adjustments(self, adjustments):
        self.adjustments = list(adjustments)
        self.selected = self.adjustments[0] if self.adjustments else None
        self._rebuild()
        self.on_selected()

    def restore(self, adjustments, selected_k=None):
        """Put back a state saved for undo (it may include removed adjustments, which the next save switches off)."""
        self.adjustments = list(adjustments)
        live = [a for a in self.adjustments if not a.removed]
        self.selected = next((a for a in live if a.k == selected_k), live[0] if live else None)
        self._rebuild()
        self.on_selected()

    def sync_brush(self, a):
        """The wheel changed a brush's size or feather on the picture: show it in the sliders."""
        rows = self._brush_rows.get(id(a))
        if not rows:
            return
        for key, value in (("size", min(a.shape.get("px", 30.0), 300)), ("hardness", a.shape["hardness"] * 100)):
            row = rows[key]
            row.quiet = True
            row.scale.set_value(value)
            row.quiet = False

    def paint_target(self):
        """What the picture draws and paints: the selected mask, its eraser while erasing, or a shape combined with it."""
        a = self.selected
        if a is None:
            return None
        if self.erasing and a.erasable:
            return a.eraser()
        return a.part_view(self.part) if any(p is self.part for p in a.parts) else a

    def _erase_rows(self, inner, a):
        """Paint parts of the mask, with all that is combined with it, away with the brush."""
        on = a is self.selected and self.erasing
        toggle = Gtk.ToggleButton(label="Erase with brush", active=on, halign=Gtk.Align.START,
                                  tooltip_text="Paint on the photo to take parts out of this mask")

        def flipped(b, a=a):
            self.selected, self.erasing, self.part = a, b.get_active(), None
            self._rebuild()
            self.on_selected()
        toggle.connect("toggled", flipped)
        inner.append(toggle)
        if not on:
            return
        inner.append(Gtk.Label(label="Red is what is taken out. Scroll changes the brush size.", xalign=0, wrap=True,
                               css_classes=["dim-label"]))
        self._paint_rows(inner, a.eraser())
        clear = Gtk.Button(label="Bring everything back", css_classes=["flat"], halign=Gtk.Align.START)

        def cleared(_b, a=a):
            a.erase = local.default_shape("brush")
            self.on_selected()
            self.changed()
        clear.connect("clicked", cleared)
        inner.append(clear)

    def _paint_rows(self, inner, view):
        """The size and hardness of the eraser or of a combined brush: they are for the strokes painted next."""
        brush = view.shape

        def set_px(v):
            brush["px"] = v
            self.on_selected()

        def set_hard(v):
            brush["hardness"] = v / 100
            self.on_selected()
        size_row = _row("Brush size", 1, 300, 1, min(brush.get("px") or max(1.0, brush["size"] * 800), 300), set_px, 0, " px")
        hard_row = _row("Hardness", 0, 100, 1, brush["hardness"] * 100, set_hard, 0, "%")
        self._brush_rows[id(view)] = {"size": size_row, "hardness": hard_row}
        inner.append(size_row)
        inner.append(hard_row)

    def _combine_rows(self, inner, a):
        """The shapes combined with the mask, and the menu that adds one."""
        for part in a.parts:
            on = a is self.selected and part is self.part and not self.erasing
            name = "%s %s" % (PART_SIGNS[part.op], PART_NAMES[part.kind].lower())
            row = Gtk.Box(spacing=4)
            show = Gtk.ToggleButton(active=on, hexpand=True, tooltip_text="Show this shape on the photo to change it")
            show.set_child(Gtk.Label(label=name, xalign=0))
            show.connect("toggled", lambda b, part=part: self._show_part(a, part if b.get_active() else None))
            row.append(show)
            rm = Gtk.Button(icon_name="user-trash-symbolic", css_classes=["flat"], tooltip_text="Remove this shape from the mask")
            rm.update_property([Gtk.AccessibleProperty.LABEL], ["Remove " + name])
            rm.connect("clicked", lambda _b, part=part: self._remove_part(a, part))
            row.append(rm)
            inner.append(row)
            if not on:
                continue
            if part.kind == "brush":
                inner.append(Gtk.Label(label="Paint on the photo. Scroll changes the brush size.", xalign=0, wrap=True,
                                       css_classes=["dim-label"]))
                self._paint_rows(inner, a.part_view(part))
            soft = {"gradient": ("Softness", "compression", 1), "ellipse": ("Feather", "border", 0)}.get(part.kind)
            if soft:
                label, key, low = soft
                inner.append(_row(label, low, 100, 1, part.shape[key] * 100,
                                  lambda v, part=part, key=key: (part.shape.__setitem__(key, v / 100), self.changed()), 0, "%"))
        if len(a.parts) >= local.MAX_PARTS:
            return
        menu = Gtk.MenuButton(label="Combine with another mask", halign=Gtk.Align.START, always_show_arrow=True,
                              tooltip_text="Add a second shape to this mask, take one out of it, or keep only where both are")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pop = Gtk.Popover(child=box)
        for op, title in local.OPS:
            box.append(Gtk.Label(label=title, xalign=0, css_classes=["caption-heading", "dim-label"], margin_top=6, margin_start=8))
            kinds = ["gradient", "ellipse"]
            if op == "add" and (a.kind != "brush" or a.parts):       # a brush mask is simply painted on
                kinds.append("brush")
            if self.on_subject:
                kinds += ["subject", "sky"]
            line = Gtk.Grid(column_spacing=2)
            for i, kind in enumerate(kinds):
                b = Gtk.Button(css_classes=["flat"], child=Gtk.Label(label=PART_NAMES[kind], xalign=0))
                b.update_property([Gtk.AccessibleProperty.LABEL], ["%s: %s" % (title, PART_NAMES[kind].lower())])
                b.connect("clicked", lambda _b, op=op, kind=kind: (pop.popdown(), self._combine(a, op, kind)))
                line.attach(b, i % 2, i // 2, 1, 1)
            box.append(line)
        menu.set_popover(pop)
        inner.append(menu)

    def _show_part(self, a, part):
        self.selected, self.part, self.erasing = a, part, False
        GLib.idle_add(self._rebuild)         # not from inside the button's own signal
        self.on_selected()

    def _remove_part(self, a, part):
        a.parts = [p for p in a.parts if p is not part]
        if part is self.part:
            self.part = None
        self._rebuild()
        self.on_selected()
        self.changed()

    def _combine(self, a, op, kind):
        if kind in ("subject", "sky"):
            self._find(kind, (a, op))
            return
        self._combined(a, op, local.default_shape(kind))

    def _combined(self, a, op, shape):
        part = a.combine(op, shape)
        if part is None:
            return False
        self.selected, self.part, self.erasing = a, part, False
        self._rebuild()
        self.on_selected()
        if part.kind != "brush" or shape.get("points"):      # nothing is painted yet
            self.changed()
        return True

    def _find(self, what, into=None):
        self._into = into
        self.on_subject(what)

    def _duplicate(self, a):
        """A copy of the mask with its sliders, to change one of the two."""
        made = local.duplicate(self.adjustments, a)
        if made is None:
            return
        self.on_added()
        self.erasing, self.part = False, None
        self._put(made)
        self.selected = made
        self._rebuild()
        self._reveal(self._cards[id(made)])
        self.on_selected()
        self.changed()

    def select(self, a):
        if self.selected is not a:
            self.erasing = False
            self.part = None
            self.selected = a
            self._rebuild_styles()
            self.on_selected()

    def _watch_hold(self, row):
        """Note while the slider of `row` is held: the mask stays out of sight then, also when the slider rests."""
        def event(_c, e):
            kind = e.get_event_type()
            if kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.TOUCH_BEGIN):
                self.held = True
            elif kind in (Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
                self.held = False
            return False
        watch = Gtk.EventControllerLegacy(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        watch.connect("event", event)
        row.scale.add_controller(watch)
        return row

    def refresh(self):
        """The mask was moved on the picture: show its new numbers in the sliders."""
        self.held = False        # the sliders are made anew: a release would not reach the new ones
        self._rebuild()

    def add_subject(self, shape, invert=False, values=None):
        """A subject, sky or background outlined by the AI becomes a new adjustment (the background is the subject's
        outline, inverted), or part of the mask it was asked for. False when all six are used."""
        into, self._into = self._into, None
        if into and any(a is into[0] and not a.removed for a in self.adjustments):
            return self._combined(into[0], into[1], shape)
        return self._add(shape["type"], shape, invert, values)

    def add_eye(self, x, y, radius, color):
        """A red or pet eye clicked on the photo becomes an adjustment like any other. False when all are used."""
        if not self._add("ellipse", local.eye_shape(x, y, radius)):
            return False
        local.fix_eye(self.selected, *color)
        self._rebuild()
        self.on_selected()
        self.changed()
        return True

    def _put(self, a):
        """Add a mask. One removed a moment ago, and not yet saved as gone, gives its number to the new one, which
        takes over what that one had switched on: the next save then changes or switches off each of those."""
        for old in self.adjustments:
            if old.removed and old.k == a.k:
                a.active_ops |= old.active_ops
        self.adjustments = [x for x in self.adjustments if not (x.removed and x.k == a.k)] + [a]

    def _add(self, kind, shape=None, invert=False, values=None):
        self.on_added()          # before anything changes: Cancel in the masking panel goes back to this
        a = local.new_adjustment(self.adjustments, kind, shape)
        if a is None:
            return False
        a.invert = invert
        a.values.update(values or {})
        self.erasing, self.part = False, None
        self._put(a)
        self.selected = a
        self._rebuild()
        self._reveal(self._cards[id(a)])
        self.on_selected()
        self.changed()
        return True

    def _reveal(self, card):
        """Bring a new mask's sliders into view: they are added below the others, often past the edge of the panel."""
        frames = []

        def tick(w, _clock):
            frames.append(1)
            if len(frames) < 3:                 # it has no place before the panel has been laid out again
                return True
            view = w.get_ancestor(Gtk.ScrolledWindow)
            ok, box = w.compute_bounds(self)
            if view is not None and ok:
                view.get_vadjustment().set_value(box.get_y())
            return False
        card.add_tick_callback(tick)

    def remove_selected(self):
        """The shape drawn on the photo goes, or the whole mask when no single shape of it is shown."""
        a = self.selected
        if a is None or a.removed:
            return
        if self.part is not None and self.part in a.parts:
            self._remove_part(a, self.part)
        else:
            self._remove(a)

    def _remove(self, a):
        a.removed = True
        if self.selected is a:
            self.selected = next((x for x in self.adjustments if not x.removed), None)
        self._rebuild()
        self.on_selected()
        self.changed(removed=True)

    def _rebuild(self):
        child = self.cards.get_first_child()
        while child:
            self.cards.remove(child)
            child = self.cards.get_first_child()
        self._cards = {}
        self._brush_rows = {}
        for a in self.adjustments:
            if not a.removed:
                card = self._card(a)
                self._cards[id(a)] = card
                self.cards.append(card)
        self._rebuild_styles()

    def _rebuild_styles(self):
        for a in self.adjustments:
            card = self._cards.get(id(a))
            if card is not None:
                (card.add_css_class if a is self.selected else card.remove_css_class)("local-selected")

    def _range_rows(self, inner, shape):
        """The sliders of a luminance or color range."""
        def put(key, scale=1.0, index=None):
            def apply(v):
                if index is None:
                    shape[key] = v * scale
                else:
                    shape[key][index] = v * scale
                self.changed()
            return apply
        pick = Gtk.Button(label="Pick from the photo", halign=Gtk.Align.START,
                          tooltip_text="Then click a spot on the photo to take its "
                                       + ("color" if shape["type"] == "color" else "brightness"))

        def picked(r, g, b):
            local.range_around(shape, r, g, b)
            self.changed()
            self._rebuild()
        pick.connect("clicked", lambda _b: self.pick_color(picked))
        inner.append(pick)
        if shape["type"] == "luminance":
            inner.append(_row("Darkest", 0, 100, 1, shape["range"][0] * 100, put("range", 0.01, 0), 0, "%"))
            inner.append(_row("Brightest", 0, 100, 1, shape["range"][1] * 100, put("range", 0.01, 1), 0, "%"))
        else:
            inner.append(_row("Hue", 0, 360, 1, shape["hue"], put("hue"), 0, "°", key="local.hue"))
            inner.append(_row("Hue width", 5, 180, 1, shape["width"], put("width"), 0, "°"))
        inner.append(_row("Range softness", 0, 50, 1, shape.get("feather", 0.1) * 100, put("feather", 0.01), 0, "%"))

    def _limit_rows(self, inner, a):
        """Limit a drawn or selected mask to a range of brightness or color, or keep that range out of it."""
        choices = [(None, "Everything in the mask"), ("luminance", "Only a luminance range"),
                   ("color", "Only a color range")]
        drop = Gtk.DropDown.new_from_strings([c[1] for c in choices])
        drop.set_selected([c[0] for c in choices].index(a.refine["type"] if a.refine else None))
        drop.update_property([Gtk.AccessibleProperty.LABEL], ["Limit the mask to"])

        def chosen(d, _p):
            kind = choices[d.get_selected()][0]
            a.refine = local.default_shape(kind) if kind else None
            self.changed()
            GLib.idle_add(self._rebuild)
        drop.connect("notify::selected", chosen)
        inner.append(drop)
        if a.refine:
            self._range_rows(inner, a.refine)
            out = Gtk.CheckButton(label="Leave that range out instead", active=a.refine.get("op") == "subtract")

            def flip(b):
                a.refine["op"] = "subtract" if b.get_active() else "intersect"
                self.changed()
            out.connect("toggled", flip)
            inner.append(out)

    def _card(self, a):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["card"],
                       margin_top=2, margin_bottom=2)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=10, margin_bottom=10,
                        margin_start=10, margin_end=10)
        card.append(inner)
        pick = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pick.connect("pressed", lambda *_a: self.select(a))
        card.add_controller(pick)
        head = Gtk.Box(spacing=8)
        title = title_of(a)
        head.append(Gtk.Label(label=title, xalign=0, hexpand=True, css_classes=["heading"]))
        twin = Gtk.Button(icon_name="edit-copy-symbolic", css_classes=["flat"], tooltip_text="Duplicate this mask and its sliders",
                          sensitive=sum(not x.removed for x in self.adjustments) < local.MAX_ADJUSTMENTS)
        twin.update_property([Gtk.AccessibleProperty.LABEL], ["Duplicate " + title])
        twin.connect("clicked", lambda _b: self._duplicate(a))
        head.append(twin)
        rm = Gtk.Button(icon_name="user-trash-symbolic", css_classes=["flat"], tooltip_text="Remove this adjustment")
        rm.update_property([Gtk.AccessibleProperty.LABEL], ["Remove " + title])
        rm.connect("clicked", lambda _b: self._remove(a))
        head.append(rm)
        inner.append(head)

        def shape(key, index=None, scale=1.0):
            def apply(v):
                if index is None:
                    a.shape[key] = v * scale
                else:
                    a.shape[key][index] = v * scale
                self.changed()
            return apply

        if geo.unplaced(a.shape):
            inner.append(Gtk.Label(label="Drag across the photo to place it.", xalign=0, wrap=True, css_classes=["dim-label"]))
        if a.kind == "brush":
            hint = ("Paint on the photo with the mouse. Hold Alt to erase. Scroll changes the brush size, Shift+scroll "
                    "the feather, Ctrl+scroll zooms." if not a.shape["points"]
                    else "Paint to add to the mask; hold Alt to erase. Scroll changes the size of the next stroke; "
                         "Ctrl+scroll zooms.")
            inner.append(Gtk.Label(label=hint, xalign=0, wrap=True, css_classes=["dim-label"]))
            px = a.shape.get("px") or max(1.0, a.shape["size"] * 800)

            def set_px(v, a=a):
                a.shape["px"] = v
                self.on_selected()
            size_row = _row("Brush size", 1, 300, 1, min(px, 300), set_px, 0, " px")
            hard_row = _row("Hardness", 0, 100, 1, a.shape["hardness"] * 100, shape("hardness", None, 0.01), 0, "%")
            self._brush_rows[id(a)] = {"size": size_row, "hardness": hard_row}
            inner.append(size_row)
            inner.append(hard_row)
            more = Gtk.CheckButton(label="Strengthen mask by overlapping", active=a.strengthen,
                                   tooltip_text="Painting over the same spot again makes the mask stronger there")
            more.connect("toggled", lambda b, a=a: (setattr(a, "strengthen", b.get_active()), self.changed()))
            inner.append(more)
            clear = Gtk.Button(label="Clear the stroke", css_classes=["flat"], halign=Gtk.Align.START)
            clear.connect("clicked", lambda _b: (a.shape["points"].clear(), a.shape.pop("breaks", None), a.shape.pop("cfg", None), self.refresh(), self.on_selected(), self.changed()))
            inner.append(clear)
        elif a.kind in local.RANGE_KINDS:
            self._range_rows(inner, a.shape)
        elif a.kind == "raster":
            inner.append(Gtk.Label(label="What was selected, down to the pixel. Red on the photo, except while "
                                         "you move a slider. Invert adjusts everything else.",
                                   xalign=0, wrap=True, css_classes=["dim-label"]))
        elif a.kind == "path":
            inner.append(Gtk.Label(label="The outline of the subject you clicked. Mask strength softens it; Invert "
                                         "adjusts everything else.", xalign=0, wrap=True, css_classes=["dim-label"]))
        # the adjustments come before the numbers of the shape, which is mostly set on the photo itself; a brush and a range
        # have to be described first
        if a.kind == "brush" or a.kind in local.RANGE_KINDS:
            inner.append(Gtk.Label(label="Adjust", xalign=0, css_classes=["heading", "dim-label"]))
        for s in local.SLIDERS:
            if s.key in local.PARTNERS:
                continue
            def set_value(v, key=s.key):
                a.set(key, v)
                self.on_adjusting()
                self.changed()
            inner.append(self._watch_hold(_row(local.LABELS[s.key], s.lo, s.hi, s.step, a.value(s.key), set_value,
                                               s.decimals, s.unit, neutral=s.neutral, key=s.key)))
        inner.append(Gtk.Label(label="Mask", xalign=0, css_classes=["heading", "dim-label"]))
        if a.kind == "gradient":
            inner.append(_row("Position across", 0, 100, 1, a.shape["anchor"][0] * 100, shape("anchor", 0, 0.01), 0, "%"))
            inner.append(_row("Position down", 0, 100, 1, a.shape["anchor"][1] * 100, shape("anchor", 1, 0.01), 0, "%"))
            inner.append(_row("Angle", -180, 180, 1, a.shape["rotation"] - (360 if a.shape["rotation"] > 180 else 0),
                              shape("rotation"), 0, "°"))
            inner.append(_row("Softness", 1, 100, 1, a.shape["compression"] * 100, shape("compression", None, 0.01), 0, "%"))
        elif a.kind == "ellipse":
            inner.append(_row("Center across", 0, 100, 1, a.shape["center"][0] * 100, shape("center", 0, 0.01), 0, "%"))
            inner.append(_row("Center down", 0, 100, 1, a.shape["center"][1] * 100, shape("center", 1, 0.01), 0, "%"))
            inner.append(_row("Width", 1, 100, 1, a.shape["radius"][0] * 100, shape("radius", 0, 0.01), 0, "%"))
            inner.append(_row("Height", 1, 100, 1, a.shape["radius"][1] * 100, shape("radius", 1, 0.01), 0, "%"))
            inner.append(_row("Angle", 0, 180, 1, a.shape["rotation"] % 180, shape("rotation"), 0, "°"))
            inner.append(_row("Feather", 0, 100, 1, a.shape["border"] * 100, shape("border", None, 0.01), 0, "%"))
        if a.kind not in local.RANGE_KINDS:
            self._combine_rows(inner, a)
        if a.erasable:
            self._erase_rows(inner, a)
        if a.kind not in local.RANGE_KINDS:
            self._limit_rows(inner, a)
        inner.append(_row("Edge feather", 0, 100, 1, a.feather * 100, lambda v: (setattr(a, "feather", v / 100), self.changed()),
                          0, "%"))
        inner.append(self._watch_hold(_row("Mask strength", 0, 100, 1, a.opacity,
                                           lambda v: (setattr(a, "opacity", v), self.on_adjusting(), self.changed()), 0, "%")))
        flip = Gtk.CheckButton(label="Invert the mask", active=a.invert)
        flip.connect("toggled", lambda b: (setattr(a, "invert", b.get_active()), self.changed()))
        inner.append(flip)
        return card

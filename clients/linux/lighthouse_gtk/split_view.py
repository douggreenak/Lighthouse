"""Before and after on one picture: the original left of a line that can be dragged, the edit right of it."""
from gi.repository import Gdk, Graphene, Gtk

from . import local_overlay as geo


class SplitView(Gtk.Widget):
    def __init__(self, picture):
        super().__init__(visible=False)
        self.picture = picture
        self.texture = None          # the photo without edits, framed like the edit
        self.at = 0.5                # where the line is, as a fraction of the photo's width
        self.set_cursor_from_name("col-resize")
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Before and after: drag to move the line"])
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda _g, x, _y: self._move(x))
        drag.connect("drag-update", lambda g, dx, _dy: self._move(g.get_start_point()[1] + dx))
        self.add_controller(drag)

    def rect(self):
        p = self.picture.get_paintable()
        w, h = (p.get_intrinsic_width(), p.get_intrinsic_height()) if p else (0, 0)
        ok, b = self.picture.compute_bounds(self)
        if not ok:
            return geo.fit_rect(self.get_width(), self.get_height(), w, h)
        x, y, fw, fh = geo.fit_rect(b.get_width(), b.get_height(), w, h)
        return (b.get_x() + x, b.get_y() + y, fw, fh)

    def _move(self, x):
        rx, _ry, rw, _rh = self.rect()
        if rw > 0:
            self.at = min(1.0, max(0.0, (x - rx) / rw))
            self.queue_draw()

    def do_snapshot(self, snapshot):
        x, y, w, h = self.rect()
        if self.texture is None or w <= 0 or h <= 0:
            return
        line = x + w * self.at
        snapshot.push_clip(Graphene.Rect().init(x, y, w * self.at, h))
        snapshot.append_texture(self.texture, Graphene.Rect().init(x, y, w, h))
        snapshot.pop()
        white, dark = Gdk.RGBA(), Gdk.RGBA()
        white.parse("white")
        dark.parse("rgba(0,0,0,0.6)")
        snapshot.append_color(dark, Graphene.Rect().init(line - 2, y, 4, h))
        snapshot.append_color(white, Graphene.Rect().init(line - 1, y, 2, h))

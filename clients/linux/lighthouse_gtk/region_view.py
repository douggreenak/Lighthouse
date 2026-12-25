"""The part of a zoomed photo that is in view, drawn sharp over the whole photo, which is there only at window size.

Drawing 45 megapixels to look at one of them made each slider move at 100% take seconds; the part in view takes a tenth."""
from gi.repository import Graphene, Gtk

from . import local_overlay as geo

MARGIN = 0.08       # drawn around the view, of its size, so a small pan shows no soft edge


def picture_rect(widget, picture):
    """Where the photo is in `widget`: the picture widget's own place (it is scrolled, and larger than the window
    while zoomed), with the photo fitted inside it."""
    p = picture.get_paintable()
    w, h = (p.get_intrinsic_width(), p.get_intrinsic_height()) if p else (0, 0)
    ok, b = picture.compute_bounds(widget)
    if not ok:
        return geo.fit_rect(widget.get_width(), widget.get_height(), w, h)
    x, y, fw, fh = geo.fit_rect(b.get_width(), b.get_height(), w, h)
    return (b.get_x() + x, b.get_y() + y, fw, fh)


def part_in_view(rect, view_w, view_h, margin=MARGIN):
    """[x, y, width, height] of the photo that shows in a view, as fractions of the photo with a margin around it."""
    x, y, w, h = rect
    if w <= 0 or h <= 0 or view_w <= 0 or view_h <= 0:
        return None
    x0, x1 = max(0.0, -x / w), min(1.0, (view_w - x) / w)
    y0, y1 = max(0.0, -y / h), min(1.0, (view_h - y) / h)
    if x1 <= x0 or y1 <= y0:
        return None
    mx, my = (x1 - x0) * margin, (y1 - y0) * margin
    x0, x1, y0, y1 = max(0.0, x0 - mx), min(1.0, x1 + mx), max(0.0, y0 - my), min(1.0, y1 + my)
    return [round(v, 5) for v in (x0, y0, x1 - x0, y1 - y0)]


def covers(place, part):
    """Whether the drawn pixels at `place` hold all of `part` (fractions)."""
    x, y, w, h, fw, fh = place
    slack = 2.0
    return (x <= part[0] * fw + slack and y <= part[1] * fh + slack
            and x + w >= (part[0] + part[2]) * fw - slack and y + h >= (part[1] + part[3]) * fh - slack)


class RegionView(Gtk.Widget):
    """Lies over the picture, in the same scrolled space, and takes no clicks."""

    def __init__(self, picture):
        super().__init__(can_target=False, hexpand=True, vexpand=True)
        self.picture = picture
        self.texture = None
        self.place = None        # [x, y, w, h, whole width, whole height] in pixels of the drawing
        self.made_from = None    # the edits it shows

    def show(self, texture, place, made_from):
        self.texture, self.place, self.made_from = texture, place, made_from
        self.queue_draw()

    def clear(self):
        if self.texture is not None:
            self.show(None, None, None)

    def do_snapshot(self, snapshot):
        if self.texture is None:
            return
        rx, ry, rw, rh = picture_rect(self, self.picture)
        x, y, w, h, fw, fh = self.place
        if rw <= 0 or rh <= 0:
            return
        k = self.get_scale_factor()
        kx, ky = rw / fw, rh / fh
        if abs(kx * k - 1) < 0.004 and abs(ky * k - 1) < 0.004:
            kx = ky = 1 / k      # 100%: one pixel of the photo on one of the screen, or everything is a little soft
            rx, ry = round(rx * k) / k, round(ry * k) / k
        snapshot.append_texture(self.texture, Graphene.Rect().init(rx + x * kx, ry + y * ky, w * kx, h * ky))

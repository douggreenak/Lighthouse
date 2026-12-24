"""The map: photos that have a position as pins on OpenStreetMap, and a way to place the selected photos."""
import os
import threading
import urllib.request

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from . import mapmath as mm  # noqa: E402
from .places import Places
from .engine import EngineError  # noqa: E402

TILE_URL = "https://tile.openstreetmap.org/%d/%d/%d.png"
MAX_ZOOM = 18


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "lighthouse", "tiles")


class TileCache:
    """Tiles from disk, or fetched once in the background (OpenStreetMap's policy asks for a user agent and a cache)."""

    def __init__(self, on_ready, fetch=None):
        self.on_ready, self._mem, self._pending = on_ready, {}, set()
        self._fetch = fetch or self._download

    def get(self, z, x, y):
        key = (z, x, y)
        if key in self._mem:
            return self._mem[key]
        path = os.path.join(cache_dir(), str(z), str(x), "%d.png" % y)
        if os.path.exists(path):
            try:
                self._mem[key] = Gdk.Texture.new_from_filename(path)
                return self._mem[key]
            except GLib.Error:
                os.remove(path)
        if key not in self._pending:
            self._pending.add(key)
            threading.Thread(target=self._run, args=(key, path), daemon=True).start()
        return None

    def _run(self, key, path):
        try:
            data = self._fetch(*key)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        except (OSError, ValueError):
            GLib.timeout_add_seconds(30, self._retry, key)     # offline: try again later, not in a tight loop
            return
        GLib.idle_add(self._done, key)

    def _retry(self, key):
        self._pending.discard(key)
        return False

    def _done(self, key):
        self._pending.discard(key)
        self.on_ready()
        return False

    @staticmethod
    def _download(z, x, y):
        from . import __version__
        req = urllib.request.Request(TILE_URL % (z, x, y), headers={"User-Agent": "Lighthouse/%s (photo library)" % __version__})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.read()


class MapWidget(Gtk.DrawingArea):
    """Drag to pan, scroll or double-click to zoom. `pins` is [(imgid, lat, lon)]; `picked(imgids)` follows a click on
    a pin, `placed(lat, lon)` a click while `placing`."""

    def __init__(self, picked, placed):
        super().__init__(hexpand=True, vexpand=True, focusable=True)
        self.picked, self.placed = picked, placed
        self.pins, self.placing = [], False
        self.lat, self.lon, self.zoom = 20.0, 0.0, 2
        self.tiles = TileCache(self.queue_draw)
        self.set_draw_func(self._draw)
        self._drag_from = None
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda g, x, y: setattr(self, "_drag_from", mm.world_px(self.lat, self.lon, self.zoom)))
        drag.connect("drag-update", self._drag)
        self.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("released", self._click)
        self.add_controller(click)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.connect("scroll", lambda _c, _dx, dy: self.zoom_by(-1 if dy > 0 else 1) or True)
        self.add_controller(wheel)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Map of photo locations"])

    def show_pins(self, pins):
        self.pins = pins
        if pins and self.get_width() > 0:
            self.lat, self.lon, self.zoom = mm.fit([(p[1], p[2]) for p in pins], self.get_width(), self.get_height())
        self.queue_draw()

    def zoom_by(self, d):
        self.zoom = min(max(self.zoom + d, 1), MAX_ZOOM)
        self.queue_draw()

    def pan(self, dx, dy):
        x, y = mm.world_px(self.lat, self.lon, self.zoom)
        self.lat, self.lon = mm.latlon(x + dx, y + dy, self.zoom)
        self.lat = min(max(self.lat, -mm.MAX_LAT), mm.MAX_LAT)
        self.queue_draw()

    def _key(self, _c, keyval, _code, _state):
        step = 80
        moves = {Gdk.KEY_Left: (-step, 0), Gdk.KEY_Right: (step, 0), Gdk.KEY_Up: (0, -step), Gdk.KEY_Down: (0, step)}
        if keyval in moves:
            self.pan(*moves[keyval])
        elif keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.zoom_by(1)
        elif keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.zoom_by(-1)
        else:
            return False
        return True

    def _drag(self, _g, dx, dy):
        if self._drag_from:
            x, y = self._drag_from
            self.lat, self.lon = mm.latlon(x - dx, y - dy, self.zoom)
            self.lat = min(max(self.lat, -mm.MAX_LAT), mm.MAX_LAT)
            self.queue_draw()

    def _screen_to_ll(self, sx, sy):
        cx, cy = mm.world_px(self.lat, self.lon, self.zoom)
        return mm.latlon(cx + sx - self.get_width() / 2, cy + sy - self.get_height() / 2, self.zoom)

    def _pin_screen(self, la, lo):
        cx, cy = mm.world_px(self.lat, self.lon, self.zoom)
        x, y = mm.world_px(la, lo, self.zoom)
        return x - cx + self.get_width() / 2, y - cy + self.get_height() / 2

    def _click(self, gesture, n_press, x, y):
        self.grab_focus()
        if self._drag_from and abs(self._drag_from[0] - mm.world_px(self.lat, self.lon, self.zoom)[0]) > 3:
            return                                    # the end of a pan is not a click
        if self.placing:
            la, lo = self._screen_to_ll(x, y)
            self.placing = False
            self.placed(la, lo)
            return
        for la, lo, ids in mm.cluster([(i, la, lo) for i, la, lo in self.pins], self.zoom):
            px, py = self._pin_screen(la, lo)
            if abs(px - x) <= 14 and abs(py - y) <= 22:
                self.picked(ids)
                return
        if n_press == 2:
            self.zoom_by(1)

    def _draw(self, _a, cr, w, h):
        cr.set_source_rgb(0.85, 0.88, 0.9)
        cr.paint()
        cx, cy = mm.world_px(self.lat, self.lon, self.zoom)
        for tx, ty, sx, sy in mm.visible_tiles(cx, cy, self.zoom, w, h):
            tex = self.tiles.get(self.zoom, tx, ty)
            if tex is not None:
                snap = Gtk.Snapshot()
                tex.snapshot(snap, mm.TILE, mm.TILE)
                node = snap.to_node()
                if node:
                    cr.save()
                    cr.translate(sx, sy)
                    node.draw(cr)
                    cr.restore()
        import math
        for la, lo, ids in mm.cluster([(i, la, lo) for i, la, lo in self.pins], self.zoom):
            px, py = self._pin_screen(la, lo)
            if not (-20 < px < w + 20 and -30 < py < h + 30):
                continue
            cr.set_source_rgb(0.85, 0.15, 0.15)
            cr.arc(px, py - 14, 10, 0, 2 * math.pi)
            cr.fill_preserve()
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2)
            cr.stroke()
            if len(ids) > 1:
                cr.set_font_size(11)
                label = str(len(ids))
                ext = cr.text_extents(label)
                cr.move_to(px - ext.width / 2 - ext.x_bearing, py - 14 + ext.height / 2)
                cr.show_text(label)
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.set_font_size(10)
        cr.move_to(w - 175, h - 6)
        cr.show_text("© OpenStreetMap contributors")


class MapPage(Adw.NavigationPage):
    """Pins for the photos with a position; "Place selected photos" then a click on the map gives them one."""

    def __init__(self, window):
        super().__init__(title="Map")
        self.window = window
        self.map = MapWidget(self._picked, self._placed)
        self.status = Gtk.Label(xalign=0, margin_start=12, margin_end=12, margin_top=6, margin_bottom=6, ellipsize=3)
        place = Gtk.Button(label="Place selected photos…", tooltip_text="Then click the map where they were taken")
        place.connect("clicked", self._place)
        clear = Gtk.Button(label="Remove position", tooltip_text="Clear the position of the selected photos")
        clear.connect("clicked", self._clear)
        header = Adw.HeaderBar()
        header.pack_start(place)
        header.pack_start(clear)
        self.places = Places(os.path.join(GLib.get_user_config_dir(), "lighthouse", "places.json"))
        self.positions = {}
        self.place_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=6, margin_bottom=6,
                                  margin_start=6, margin_end=6)
        self.places_pop = Gtk.Popover(child=self.place_list)
        saved = Gtk.MenuButton(label="Saved places", popover=self.places_pop,
                               tooltip_text="Name a spot once, then give it to other photos")
        self.places_pop.connect("show", lambda _p: self._fill_places())
        header.pack_start(saved)
        for label, d in (("+", 1), ("−", -1)):
            b = Gtk.Button(label=label, tooltip_text="Zoom in" if d > 0 else "Zoom out")
            b.update_property([Gtk.AccessibleProperty.LABEL], ["Zoom in" if d > 0 else "Zoom out"])
            b.connect("clicked", lambda _b, d=d: self.map.zoom_by(d))
            header.pack_end(b)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.map)
        box.append(self.status)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(header)
        self.set_child(view)
        self.connect("shown", lambda _p: self.reload())

    def reload(self):
        self.window.engine.call("list_locations").add_done_callback(lambda f: GLib.idle_add(self._loaded, f))

    def _loaded(self, f):
        try:
            rows = f.result().json
        except (EngineError, ValueError) as e:
            self.status.set_text("Could not read the locations: %s" % e)
            return
        self.names = {r["imgid"]: r["filename"] for r in rows}
        self.positions = {r["imgid"]: (r["latitude"], r["longitude"]) for r in rows}
        self.map.show_pins([(r["imgid"], r["latitude"], r["longitude"]) for r in rows])
        self.status.set_text("%d photo%s with a position" % (len(rows), "" if len(rows) == 1 else "s")
                             if rows else "No photo has a position yet. Select some, press Place, and click the map.")

    def _picked(self, ids):
        names = [self.names.get(i, str(i)) for i in ids]
        self.status.set_text(names[0] if len(names) == 1 else "%d photos: %s…" % (len(names), ", ".join(names[:3])))
        self.window.select_imgids(ids)

    def _place(self, _b):
        if not self.window.picked_photos():
            self.window.toast("Select the photos to place first")
            return
        self.map.placing = True
        self.status.set_text("Click the map where the selected photos were taken")

    # -- saved places ----------------------------------------------------
    def _fill_places(self):
        child = self.place_list.get_first_child()
        while child:
            self.place_list.remove(child)
            child = self.place_list.get_first_child()
        for name, lat, lon in self.places.items():
            row = Gtk.Box(spacing=4)
            use = Gtk.Button(label=name, css_classes=["flat"], hexpand=True,
                             tooltip_text="Give the selected photos this position")
            use.connect("clicked", lambda _b, a=lat, o=lon: self._use_place(a, o))
            drop = Gtk.Button(icon_name="user-trash-symbolic", css_classes=["flat"], tooltip_text="Forget this place")
            drop.update_property([Gtk.AccessibleProperty.LABEL], ["Forget " + name])
            drop.connect("clicked", lambda _b, n=name: (self.places.remove(n), self._fill_places()))
            row.append(use)
            row.append(drop)
            self.place_list.append(row)
        entry = Gtk.Entry(placeholder_text="Name the selected photo's spot", width_chars=28)
        entry.connect("activate", lambda e: self.save_place(e.get_text()))
        self.place_list.append(entry)

    def save_place(self, name):
        """Remember where the first selected photo with a position is."""
        where = next((self.positions[p.imgid] for p in self.window.picked_photos() if p.imgid in self.positions), None)
        if not name.strip():
            return
        if where is None:
            self.status.set_text("Select a photo that has a position, then name its spot")
        else:
            self.places.save(name, *where)
            self.status.set_text("Saved place " + name.strip())
        self.places_pop.popdown()

    def _use_place(self, lat, lon):
        self.places_pop.popdown()
        if not self.window.picked_photos():
            self.window.toast("Select the photos to place first")
            return
        self.map.lat, self.map.lon = lat, lon
        self.map.queue_draw()
        self._placed(lat, lon)

    def _placed(self, lat, lon):
        ids = [p.imgid for p in self.window.picked_photos()]
        self.window.engine.call("set_location", imgids=ids, latitude=lat, longitude=lon).add_done_callback(
            lambda f: GLib.idle_add(self.reload))

    def _clear(self, _b):
        ids = [p.imgid for p in self.window.picked_photos()]
        if ids:
            self.window.engine.call("set_location", imgids=ids, clear=True).add_done_callback(
                lambda f: GLib.idle_add(self.reload))

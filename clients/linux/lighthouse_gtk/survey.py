"""Survey: a few photos side by side, to choose between them."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from .app_text import rating_text  # noqa: E402
from .culling import action_for, plan  # noqa: E402
from .engine import EngineError  # noqa: E402

SURVEY_SIZE = 900
MAX_PHOTOS = 8


class SurveyPage(Adw.NavigationPage):
    """Click a photo (or use the arrow keys) to make it current, then rate it, reject it or
    label it as in the grid; Delete takes it out of the survey, Escape goes back."""

    def __init__(self, window, photos):
        super().__init__(title="Survey")
        self.window = window
        self.photos = list(photos[:MAX_PHOTOS])
        self.current = 0
        self.cells = []
        self.row = Gtk.Box(spacing=8, homogeneous=True, margin_start=8, margin_end=8, margin_bottom=8)
        header = Adw.HeaderBar()
        self.hint = Gtk.Label(css_classes=["dim-label"],
                              label="Click a photo, then 1-5 rate, X reject, 6-9 label, Delete drops it")
        header.set_title_widget(self.hint)
        view = Adw.ToolbarView(content=self.row)
        view.add_top_bar(header)
        self.set_child(view)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        self.set_focusable(True)
        self._build()
        self.connect("shown", lambda _p: self.grab_focus())

    def _build(self):
        child = self.row.get_first_child()
        while child:
            self.row.remove(child)
            child = self.row.get_first_child()
        self.cells = []
        for i, photo in enumerate(self.photos):
            pic = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, hexpand=True, vexpand=True)
            pic.update_property([Gtk.AccessibleProperty.LABEL], [os.path.basename(photo.path)])
            caption = Gtk.Label(xalign=0, ellipsize=3)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["card"])
            box.append(pic)
            box.append(caption)
            click = Gtk.GestureClick()
            click.connect("pressed", lambda *_a, i=i: self._select(i))
            box.add_controller(click)
            self.row.append(box)
            self.cells.append((box, pic, caption))
            self._load(photo, pic)
        self.current = min(self.current, max(len(self.photos) - 1, 0))
        self._refresh()

    def _load(self, photo, pic):
        def done(f):
            try:
                data = f.result().image_bytes
            except EngineError:
                return
            if data:
                GLib.idle_add(self._show, pic, data)

        self.window.engine.call("preview", imgid=photo.imgid, size=SURVEY_SIZE).add_done_callback(done)

    @staticmethod
    def _show(pic, data):
        try:
            pic.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        except GLib.Error:
            pass
        return GLib.SOURCE_REMOVE

    def _refresh(self):
        for i, (box, _pic, caption) in enumerate(self.cells):
            p = self.photos[i]
            caption.set_text("%s   %s" % (os.path.basename(p.path), rating_text(p.rating, p.rejected)))
            (box.add_css_class if i == self.current else box.remove_css_class)("survey-current")
            box.set_opacity(1.0 if i == self.current else 0.82)

    def _select(self, i):
        self.current = i
        self._refresh()
        self.grab_focus()

    def _on_key(self, _ctl, keyval, _code, state):
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        if keyval == Gdk.KEY_Escape:
            self.window.nav.pop()
        elif keyval == Gdk.KEY_Left:
            self._select(max(self.current - 1, 0))
        elif keyval == Gdk.KEY_Right:
            self._select(min(self.current + 1, len(self.photos) - 1))
        elif keyval in (Gdk.KEY_Delete, Gdk.KEY_BackSpace):
            if len(self.photos) > 1:
                del self.photos[self.current]
                self._build()
            else:
                self.window.nav.pop()
        else:
            char = chr(keyval) if 0 < keyval < 128 else ""
            action = action_for(char) if char else None
            if action is None or not self.photos:
                return False
            self.window.cull([self.photos[self.current]], action)
            GLib.timeout_add(150, lambda: self._refresh() or GLib.SOURCE_REMOVE)
        return True

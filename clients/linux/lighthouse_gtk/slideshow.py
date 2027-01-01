"""Slideshow: the chosen photos full screen, one after another."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from . import screen_color  # noqa: E402
from .engine import EngineError  # noqa: E402
from .slideshow_state import Show  # noqa: E402

SIZE = 2000            # the preview fetched for each photo: sharp on most screens, and quick to make
HIDE_CHROME_MS = 2500  # the caption and help fade away when the pointer rests


class SlideshowPage(Adw.NavigationPage):
    """Space plays and pauses, the arrow keys move, + and - change the speed, Escape leaves."""

    def __init__(self, window, photos, shuffle=False, interval=5):
        super().__init__(title="Slideshow")
        self.window = window
        self.show = Show(photos, interval=interval, shuffle=shuffle)
        self._textures = {}      # imgid -> Gdk.Texture, for the photo on screen and the next one
        self._timer = 0
        self._token = 0          # a late answer for a photo already left is dropped
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, hexpand=True, vexpand=True, css_classes=["slideshow"])
        self.caption = Gtk.Label(xalign=0, css_classes=["slideshow-caption"], halign=Gtk.Align.START,
                                 valign=Gtk.Align.END, margin_start=16, margin_bottom=12)
        self.help = Gtk.Label(label="Space play/pause   \u2190 \u2192 move   + - speed   Esc leave", css_classes=["slideshow-caption"],
                              halign=Gtk.Align.END, valign=Gtk.Align.END, margin_end=16, margin_bottom=12)
        overlay = Gtk.Overlay(child=self.picture, css_classes=["slideshow"])
        overlay.add_overlay(self.caption)
        overlay.add_overlay(self.help)
        self.set_child(overlay)
        self.set_focusable(True)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda *_a: self.step(1))
        self.picture.add_controller(click)
        self.connect("shown", self._on_shown)
        self.connect("hidden", self._on_hidden)

    # -- life cycle -----------------------------------------------------
    def _on_shown(self, _p):
        self.grab_focus()
        self.window.fullscreen()
        self._go()

    def _on_hidden(self, _p):
        self._stop_timer()
        self.window.unfullscreen()

    # -- showing a photo ------------------------------------------------
    def _go(self):
        photo = self.show.current
        if photo is None:
            return
        self._token += 1
        self.picture.update_property([Gtk.AccessibleProperty.LABEL], [os.path.basename(photo.path)])
        self._set_caption()
        tex = self._textures.get(photo.imgid)
        if tex is not None:
            self.picture.set_paintable(tex)
            self._arm()
        else:
            self._fetch(photo, self._token, show=True)
        self._prefetch()

    def _set_caption(self):
        photo = self.show.current
        state = "" if self.show.playing else "   (paused)"
        self.caption.set_text("%s   %s%s" % (os.path.basename(photo.path), self.show.position(), state))

    def _fetch(self, photo, token, show):
        def done(f):
            try:
                data = f.result().image_bytes
            except EngineError:
                data = None
            GLib.idle_add(self._arrived, photo.imgid, data, token, show)

        self.window.engine.call("preview", imgid=photo.imgid, size=SIZE, format="jpeg", **screen_color.args()).add_done_callback(done)

    def _arrived(self, imgid, data, token, show):
        if data:
            try:
                self._textures[imgid] = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            except GLib.Error:
                pass
        # keep only what is on screen and about to be
        keep = {p.imgid for p in (self.show.current, self.show.upcoming()) if p is not None}
        for k in list(self._textures):
            if k not in keep:
                del self._textures[k]
        if show and token == self._token:
            tex = self._textures.get(imgid)
            if tex is not None:
                self.picture.set_paintable(tex)
            self._arm()          # a photo that could not be made is skipped by the timer like any other
        return GLib.SOURCE_REMOVE

    def _prefetch(self):
        nxt = self.show.upcoming()
        if nxt is not None and nxt.imgid not in self._textures:
            self._fetch(nxt, self._token, show=False)

    # -- timing ---------------------------------------------------------
    def _stop_timer(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _arm(self):
        self._stop_timer()
        if self.show.playing:
            self._timer = GLib.timeout_add_seconds(self.show.interval, self._tick)

    def _tick(self):
        self._timer = 0
        if self.show.next():
            self._go()
        else:
            self._set_caption()      # the last photo of a show that does not loop
        return GLib.SOURCE_REMOVE

    def step(self, direction):
        moved = self.show.next() if direction > 0 else self.show.prev()
        if moved:
            self._go()

    # -- keys -----------------------------------------------------------
    def _on_key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.window.nav.pop()
        elif keyval == Gdk.KEY_space:
            self.show.toggle()
            self._set_caption()
            self._arm()
        elif keyval in (Gdk.KEY_Right, Gdk.KEY_Page_Down, Gdk.KEY_Down):
            self.step(1)
        elif keyval in (Gdk.KEY_Left, Gdk.KEY_Page_Up, Gdk.KEY_Up):
            self.step(-1)
        elif keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.show.faster()
            self._arm()
            self.window.toast("%d seconds a photo" % self.show.interval)
        elif keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.show.slower()
            self._arm()
            self.window.toast("%d seconds a photo" % self.show.interval)
        else:
            return False
        return True

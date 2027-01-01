"""A second window with nothing but the photo being worked on, for another display. It follows the open or selected
photo and its edits; F11 or a double click fills the screen."""
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from . import screen_color  # noqa: E402
from .engine import EngineError  # noqa: E402

LOOK_EVERY = 1200       # ms between looks for another photo or a changed edit
SIZE = 2560


class SecondScreen(Adw.Window):
    """`current()` returns the imgid to show, or None."""

    def __init__(self, engine, current, application):
        super().__init__(title="Lighthouse: second screen", default_width=960, default_height=640,
                         application=application)
        self.engine, self.current = engine, current
        self.shown = None           # (imgid, edit history) of the picture on screen
        self.busy = False
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True)
        self.picture.update_property([Gtk.AccessibleProperty.LABEL], ["The photo, large"])
        back = Gtk.Box(css_classes=["second-screen"])
        self.picture.set_hexpand(True)
        back.append(self.picture)
        style = Gtk.CssProvider()
        style.load_from_string(".second-screen { background: black; }")
        Gtk.StyleContext.add_provider_for_display(self.get_display(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.set_content(back)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda _g, n, _x, _y: n == 2 and self.toggle_full())
        back.add_controller(click)
        self.timer = GLib.timeout_add(LOOK_EVERY, self.look)
        self.connect("close-request", self._closing)
        self.look()

    def _closing(self, *_a):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        return False

    def toggle_full(self):
        self.set_fullscreened(not self.is_fullscreen())

    def _key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_F11:
            self.toggle_full()
        elif keyval == Gdk.KEY_Escape:
            if self.is_fullscreen():
                self.unfullscreen()
            else:
                self.close()
        else:
            return False
        return True

    def look(self):
        imgid = self.current()
        if imgid is None or self.busy:
            return GLib.SOURCE_CONTINUE
        self.busy = True
        shown = self.shown

        def work():
            try:
                history = self.engine.call("get_history", imgid=imgid).result(120)
                state = (imgid, history.text)
                if state != shown:
                    res = self.engine.call("preview", imgid=imgid, size=SIZE, format="jpeg", **screen_color.args()).result(300)
                    if not res.is_error and res.image_bytes:
                        GLib.idle_add(self._show, state, res.image_bytes)
                        return
            except (EngineError, ValueError):
                pass                # the main window says what is wrong
            GLib.idle_add(self._done)
        threading.Thread(target=work, daemon=True).start()
        return GLib.SOURCE_CONTINUE

    def _show(self, state, data):
        self.picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        self.shown = state
        self._done()

    def _done(self):
        self.busy = False

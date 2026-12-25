"""What the editor has to say, over the top of the photo: what to click next, or what just happened."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

SHOWN_S = 8


class StatusLine(Gtk.Label):
    """A message goes away by itself after a while, unless `waiting()` says that the photo is still to be clicked."""

    def __init__(self, waiting):
        super().__init__(css_classes=["slideshow-caption"], halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=12,
                         wrap=True, max_width_chars=60, justify=Gtk.Justification.CENTER, visible=False, can_target=False,
                         accessible_role=Gtk.AccessibleRole.STATUS)
        self._waiting = waiting
        self._fade = 0
        self._muted = False
        self.connect("unrealize", lambda *_a: self._stop())

    def _stop(self):
        if self._fade:
            GLib.source_remove(self._fade)
            self._fade = 0

    def set_text(self, text):
        self._stop()
        super().set_text(text)
        self.set_visible(bool(text) and not self._muted)
        if text and not self._muted:
            self._fade = GLib.timeout_add_seconds(SHOWN_S, self._over)

    def _over(self):
        if self._waiting():
            return GLib.SOURCE_CONTINUE
        self._fade = 0
        self.set_text("")
        return GLib.SOURCE_REMOVE

    def clear(self, text):
        """Take back this message, if it is the one shown."""
        if self.get_text() == text:
            self.set_text("")

    def mute(self):
        """Say nothing from now on."""
        self._muted = True
        self.set_text("")

"""The editor's tools under the histogram: a picture and a name each, and a dot on those the photo was edited with."""
import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

CSS = """
.tool-btn { padding: 5px 2px 4px 2px; min-width: 0; min-height: 0; border-radius: 7px; }
.tool-btn label { font-size: 0.78em; font-weight: 600; }
.tool-btn:checked { background: @accent_bg_color; color: @accent_fg_color; }
.tool-dot { min-width: 5px; min-height: 5px; border-radius: 3px; background: @accent_color; }
.tool-btn:checked .tool-dot { background: @accent_fg_color; }
"""


# each draws in a square of 18; drawn here because no icon theme has these six
def _crop(c):
    c.move_to(5, 1)
    c.line_to(5, 13)
    c.line_to(17, 13)
    c.move_to(1, 5)
    c.line_to(13, 5)
    c.line_to(13, 17)
    c.stroke()


def _heal(c):
    c.translate(9, 9)
    c.rotate(-math.pi / 4)
    w, h, r = 8, 3.6, 3.2
    for x, y, a in ((w - r, -h + r, -0.5), (w - r, h - r, 0), (-w + r, h - r, 0.5), (-w + r, -h + r, 1)):
        c.arc(x, y, r, a * math.pi, (a + 0.5) * math.pi)
    c.close_path()
    c.move_to(-3, -h)
    c.line_to(-3, h)
    c.move_to(3, -h)
    c.line_to(3, h)
    c.stroke()
    for x, y in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        c.arc(x, y, 0.55, 0, 2 * math.pi)
        c.fill()


def _masks(c):
    c.arc(9, 9, 4.6, 0, 2 * math.pi)
    c.fill()
    c.set_dash([2.1, 1.93])
    c.arc(9, 9, 7.7, 0, 2 * math.pi)
    c.stroke()
    c.set_dash([])


def _curve(c):
    c.move_to(3, 15)
    c.curve_to(8, 14.5, 9.5, 3.5, 15, 3)
    c.stroke()
    for x, y in ((3, 15), (15, 3)):
        c.arc(x, y, 1.9, 0, 2 * math.pi)
        c.fill()


def _color(c):
    def drop():
        c.move_to(9, 1.6)
        c.curve_to(11, 5, 14.2, 8, 14.2, 11.4)
        c.arc(9, 11.4, 5.2, 0, math.pi)
        c.curve_to(3.8, 8, 7, 5, 9, 1.6)
        c.close_path()
    drop()
    c.stroke()
    c.save()
    c.rectangle(0, 10, 18, 8)
    c.clip()
    drop()
    c.fill()
    c.restore()


def _grading(c):
    for x, y in ((9, 6.2), (6, 11.4), (12, 11.4)):
        c.new_sub_path()
        c.arc(x, y, 4.6, 0, 2 * math.pi)
        c.stroke()


ICONS = {"Crop": _crop, "Heal": _heal, "Masks": _masks, "Curve": _curve, "Color": _color, "Grading": _grading}


class ToolButton(Gtk.ToggleButton):
    def __init__(self, name, tooltip):
        super().__init__(css_classes=["flat", "tool-btn"], tooltip_text=tooltip, hexpand=True)
        self.name = tooltip.split(" (")[0]
        icon = Gtk.DrawingArea(content_width=18, content_height=18, halign=Gtk.Align.CENTER)
        icon.set_draw_func(self._draw, ICONS[name])
        self.connect("state-flags-changed", lambda *_a: icon.queue_draw())      # it is drawn in the text's color
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        box.append(icon)
        box.append(Gtk.Label(label=name))
        self._dot = Gtk.Box(css_classes=["tool-dot"], halign=Gtk.Align.END, valign=Gtk.Align.START, visible=False, can_target=False)
        over = Gtk.Overlay(child=box)
        over.add_overlay(self._dot)
        self.set_child(over)
        self.set_edited(False)

    @staticmethod
    def _draw(area, c, w, h, paint):
        color = area.get_color()
        c.set_source_rgba(color.red, color.green, color.blue, color.alpha)
        c.scale(w / 18, h / 18)
        c.set_line_width(1.5)
        c.set_line_cap(1)
        c.set_line_join(1)
        paint(c)

    def set_edited(self, on):
        """Show whether the photo has edits made with this tool."""
        self._dot.set_visible(on)
        self.update_property([Gtk.AccessibleProperty.LABEL], [self.name + (", has edits" if on else "")])

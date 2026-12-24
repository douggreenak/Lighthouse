"""The Spot removal section of the editor panel: heal or clone circles placed by clicking on the photo."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from . import spots as spots_mod  # noqa: E402
from .local_panel import _row  # noqa: E402


class SpotPanel(Gtk.Box):
    """`changed()` follows every edit; the editor then previews and saves `spots`. `placing` says a click on the photo adds a spot."""

    def __init__(self, changed, toggled=None, ai_remove=None, fix_eye=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8, margin_bottom=10)
        self.changed = changed
        self.on_dust = lambda: None      # the picture needs drawing again, nothing was edited
        self.on_toggled = toggled or (lambda: None)
        self.spots = spots_mod.SpotSet()
        self.place = Gtk.ToggleButton(label="Place spots on the photo", css_classes=["flat"],
                                      tooltip_text="Click a blemish to remove it; drag the dot of its source circle to choose what it copies")
        self.place.connect("toggled", lambda _b: self.on_toggled())
        self.append(self.place)
        if ai_remove:
            ai = Gtk.Button(label="AI Remove", css_classes=["suggested-action"],
                            tooltip_text="Click an object and Lighthouse outlines it and heals it away from the "
                                         "surrounding picture (runs on this computer)")
            ai.update_property([Gtk.AccessibleProperty.DESCRIPTION],
                               ["Click an object on the photo to remove it"])
            ai.connect("clicked", lambda _b: (self.place.set_active(False), ai_remove("remove")))
            self.append(ai)
        if fix_eye:
            eye = Gtk.Button(label="Fix red or pet eye", css_classes=["flat"],
                             tooltip_text="Click the glowing pupil. Spot size sets how big an area is fixed")
            eye.connect("clicked", lambda _b: (self.place.set_active(False), fix_eye()))
            self.append(eye)
        self.dust = Gtk.ToggleButton(label="Make dust easy to see", css_classes=["flat"],
                                     tooltip_text="Shows edges only, white on black, so faint sensor spots stand out")
        self.dust.connect("toggled", lambda _b: self.on_dust())
        self.append(self.dust)
        modes = Gtk.Box(spacing=8)
        first = None
        for algo, label in spots_mod.ALGOS:
            b = Gtk.ToggleButton(label=label, group=first, active=algo == "heal")
            first = first or b
            b.connect("toggled", lambda b, algo=algo: b.get_active() and setattr(self.spots, "algo", algo))
            modes.append(b)
        self.append(modes)
        self.append(_row("Spot size", 1, 20, 1, spots_mod.DEFAULT_RADIUS * 100, lambda v: setattr(self.spots, "radius", v / 100), 0, "%"))
        self.count = Gtk.Label(xalign=0, css_classes=["dim-label"])
        self.append(self.count)
        self.clear = Gtk.Button(label="Remove all spots", css_classes=["flat"], halign=Gtk.Align.START)
        self.clear.connect("clicked", lambda _b: self._clear())
        self.append(self.clear)
        self.refresh()

    @property
    def placing(self):
        return self.place.get_active()

    def set_spots(self, spot_set):
        algo, radius = self.spots.algo, self.spots.radius
        self.spots = spot_set
        self.spots.algo, self.spots.radius = algo, radius
        self.refresh()

    def refresh(self):
        n = len(self.spots.spots)
        self.count.set_text("No spots yet." if n == 0 else "%d spot%s" % (n, "" if n == 1 else "s"))
        self.clear.set_sensitive(n > 0)

    def _clear(self):
        self.spots.spots = []
        self.refresh()
        self.changed()

"""The Spot removal section of the editor panel: heal or clone circles placed by clicking on the photo."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from . import spots as spots_mod  # noqa: E402
from .local_panel import _row  # noqa: E402


class SpotPanel(Gtk.Box):
    """`changed()` follows every edit; the editor then previews and saves `spots`. `placing` says a click on the photo adds a spot."""

    def __init__(self, changed, toggled=None, removing=None, fix_eye=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8, margin_bottom=10)
        self.changed = changed
        self.on_dust = lambda: None      # the picture needs drawing again, nothing was edited
        self.on_toggled = toggled or (lambda: None)
        self.spots = spots_mod.SpotSet()
        self.place = Gtk.ToggleButton(label="Place spots on the photo",
                                      tooltip_text="Click a blemish to remove it. Drag a spot to move it, or its dashed circle to choose what it copies")
        def placing(_b):
            if self.place.get_active() and getattr(self, "paint", None) is not None:
                self.paint.set_active(False)
            self.on_toggled()
        self.place.connect("toggled", placing)
        self.append(self.place)
        self.paint = Gtk.ToggleButton(label="Paint to remove",
                                      tooltip_text="Paint over an object and it is healed away when you let go. "
                                                   "Scroll to change the brush size")

        def painting(_b):
            if self.paint.get_active():
                self.place.set_active(False)
            if removing:
                removing(self.paint.get_active())
        self.paint.connect("toggled", painting)
        self.ai = Gtk.CheckButton(label="Fill with AI",
                                  tooltip_text="What you paint is filled in with new detail, made on this computer. For "
                                               "things that cannot be covered by copying another part of the photo")
        if removing:
            self.append(self.paint)
            self.append(self.ai)
        if fix_eye:
            eye = Gtk.Button(label="Fix red or pet eye",
                             tooltip_text="Click the glowing pupil. Spot size sets how big an area is fixed")
            eye.connect("clicked", lambda _b: (self.place.set_active(False), fix_eye()))
            self.append(eye)
        self.dust = Gtk.ToggleButton(label="Make dust easy to see",
                                     tooltip_text="Shows edges only, white on black, so faint sensor spots stand out")
        self.dust.connect("toggled", lambda _b: self.on_dust())
        self.append(self.dust)
        self.on_find = lambda: None
        self.find = Gtk.Button(label="Find dust", tooltip_text="Look for sensor dust on skies and other smooth areas and heal it")
        self.find.connect("clicked", lambda _b: self.on_find())
        self.append(self.find)
        modes = Gtk.Box(css_classes=["linked"], homogeneous=True)
        first = None
        self._algos = {}
        for algo, label in spots_mod.ALGOS:
            b = Gtk.ToggleButton(label=label, group=first, active=algo == "heal")
            first = first or b
            self._algos[algo] = b
            b.connect("toggled", lambda b, algo=algo: b.get_active() and self._set(algo=algo))
            modes.append(b)
        self.append(modes)
        def sized(v):
            self._set(radius=v / 100)
            self.on_size()
        self.on_size = lambda: None
        self.size = _row("Spot size", 1, 20, 1, spots_mod.DEFAULT_RADIUS * 100, sized, 0, "%")
        self.append(self.size)
        self.count = Gtk.Label(xalign=0, css_classes=["dim-label"])
        self.append(self.count)
        self.remove = Gtk.Button(label="Remove this spot", tooltip_text="Remove the orange spot (Delete)")
        self.remove.connect("clicked", lambda _b: self.remove_selected())
        self.append(self.remove)
        self.clear = Gtk.Button(label="Remove all spots")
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
        one = self.spots.current()
        self.remove.set_sensitive(one is not None)
        if one:                                     # size and kind show the selected spot's own
            # shown only: a spot smaller than the slider goes must not be enlarged by being selected
            self.size.quiet = True
            self.size.scale.set_value(one.radius * 100)
            self.size.quiet = False
            self._algos[one.algo].set_active(True)

    def _set(self, **values):
        if self.spots.change(**values):
            self.changed()

    def remove_selected(self):
        """Take the selected spot away. True when there was one."""
        if not self.spots.remove_selected():
            return False
        self.refresh()
        self.changed()
        return True

    def _clear(self):
        self.spots.spots = []
        self.spots.selected = None
        self.refresh()
        self.changed()

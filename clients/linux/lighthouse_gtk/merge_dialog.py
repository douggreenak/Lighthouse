"""The window for HDR merges and panoramas: every setting in one place, and the choice of what happens to the source
photos. It opens again from a merged photo (Photo menu, or the button in the editor), to change a setting and redo the merge."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from . import prefs  # noqa: E402

# key, label, help, low, high, step, default, digits
HDR_WEIGHTS = (
    ("contrast", "Detail", "How much sharp, detailed areas count when choosing between the exposures", 0, 2, 0.1, 1.0, 1),
    ("saturation", "Colour", "How much rich colours count", 0, 2, 0.1, 1.0, 1),
    ("exposure", "Well exposed", "How much areas that are neither too dark nor too bright count", 0, 2, 0.1, 0.0, 1),
)
PANO_SCALES = (
    ("confidence", "Join eagerness", "Lower joins photos even when they have little in common; higher is stricter", 0.1, 1.0, 0.05, 0.6, 2),
)
KEEP = "Keep them in the filmstrip"
HIDE = "Hide them (they stay in the project)"


def defaults(mode):
    if mode == "hdr":
        d = {"align": 1, "quality": 95}
        d.update({k: v for k, _l, _h, _lo, _hi, _s, v, _d in HDR_WEIGHTS})
        return d
    return {"confidence": 0.6, "crop": 1, "scans": 0, "quality": 95}


class MergeDialog(Adw.Dialog):
    """`on_done(settings, hide_sources)` is called with what the user chose when they press the button."""

    def __init__(self, mode, count, settings=None, hide_sources=None, on_done=None, redo=False):
        title = "HDR merge" if mode == "hdr" else "Panorama"
        super().__init__(title=title + (" settings" if redo else ""), content_width=520)
        self.mode, self.on_done = mode, on_done
        self.values = dict(defaults(mode))
        self.values.update(settings or {})
        self.widgets = {}
        page = Adw.PreferencesPage()
        intro = Adw.PreferencesGroup(
            description=("%d photos will be combined into one. The photos themselves are never changed; the result is kept in the project."
                         % count) if not redo else
            "The merge is made again from the same %d photos with these settings; the picture is replaced." % count)
        page.add(intro)
        g = Adw.PreferencesGroup(title="Settings")
        if mode == "hdr":
            self._switch(g, "align", "Line the photos up", "Corrects the small shifts of shots taken without a tripod")
            for key, label, hlp, lo, hi, step, _d, digits in HDR_WEIGHTS:
                self._scale(g, key, label, hlp, lo, hi, step, digits)
        else:
            for key, label, hlp, lo, hi, step, _d, digits in PANO_SCALES:
                self._scale(g, key, label, hlp, lo, hi, step, digits)
            self._switch(g, "crop", "Crop the ragged edge", "Cuts away the empty corners the stitching leaves")
            self._switch(g, "scans", "Flat subject", "For a map, a document or a wall photographed in pieces, rather than a view seen by turning around")
        q = Adw.SpinRow(title="JPEG quality", subtitle="Higher is a bigger file",
                        adjustment=Gtk.Adjustment(value=self.values.get("quality", 95), lower=50, upper=100, step_increment=1, page_increment=5))
        g.add(q)
        self.widgets["quality"] = q
        page.add(g)
        sg = Adw.PreferencesGroup(title="The photos it is made from")
        self.hide_row = Adw.ComboRow(title="After merging", model=Gtk.StringList.new([KEEP, HIDE]))
        if hide_sources is None:
            hide_sources = bool(prefs.get("merge_hide_sources", False))
        self.hide_row.set_selected(1 if hide_sources else 0)
        sg.add(self.hide_row)
        page.add(sg)
        reset = Gtk.Button(label="Reset settings", css_classes=["flat"], halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        reset.connect("clicked", lambda _b: self._reset())
        go = Gtk.Button(label="Make the merge again" if redo else ("Merge" if mode == "hdr" else "Stitch"), css_classes=["suggested-action"])
        go.connect("clicked", self._go)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _b: self.close())
        bar = Gtk.Box(spacing=8, margin_top=8, margin_bottom=12, margin_start=16, margin_end=16)
        bar.append(reset)
        spacer = Gtk.Box(hexpand=True)
        bar.append(spacer)
        bar.append(cancel)
        bar.append(go)
        view = Adw.ToolbarView(content=page)
        view.add_bottom_bar(bar)
        view.add_top_bar(Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False))
        self.set_child(view)
        self.set_default_widget(go)

    def _switch(self, group, key, title, hlp):
        row = Adw.SwitchRow(title=title, subtitle=hlp, active=bool(self.values.get(key, 1)))
        group.add(row)
        self.widgets[key] = row

    def _scale(self, group, key, title, hlp, lo, hi, step, digits):
        row = Adw.SpinRow(title=title, subtitle=hlp, digits=digits,
                          adjustment=Gtk.Adjustment(value=self.values.get(key, lo), lower=lo, upper=hi, step_increment=step, page_increment=step * 5))
        group.add(row)
        self.widgets[key] = row

    def _reset(self):
        d = defaults(self.mode)
        for key, w in self.widgets.items():
            if isinstance(w, Adw.SwitchRow):
                w.set_active(bool(d.get(key, 1)))
            else:
                w.set_value(d.get(key, 95))

    def chosen(self):
        out = {}
        for key, w in self.widgets.items():
            out[key] = (1 if w.get_active() else 0) if isinstance(w, Adw.SwitchRow) else round(w.get_value(), 3)
        out["quality"] = int(out["quality"])
        return out

    def _go(self, _b):
        hide = self.hide_row.get_selected() == 1
        prefs.put("merge_hide_sources", hide)
        settings = self.chosen()
        self.close()
        if self.on_done:
            self.on_done(settings, hide)

"""Import with options: copy from a card or folder, rename, keep a second copy, apply a preset and keywords."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

import os  # noqa: E402

from . import folders  # noqa: E402
from .pick_photos import PickPhotos  # noqa: E402
from .ingest_args import DEFAULT_RENAME, ingest_args, rename_problem, summary  # noqa: E402
from .ingest_presets import IngestPresets  # noqa: E402


def default_presets():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return IngestPresets(os.path.join(base, "lighthouse", "ingest-presets.json"))


class IngestDialog(Adw.Dialog):
    def __init__(self, window, presets=None):
        super().__init__(title="Import with options", content_width=520)
        self.window = window
        self.presets = presets or default_presets()
        self.paths = {"source": "", "destination": "", "backup": ""}
        self.rows = {}
        group = Adw.PreferencesGroup(margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        self.preset_row = Adw.ComboRow(title="Preset", subtitle="Where, how renamed, keywords and develop preset for a kind of shoot")
        self._fill_presets()
        self.preset_row.connect("notify::selected", self._on_preset)
        save = Gtk.Button(icon_name="document-save-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Save these settings as a preset")
        save.update_property([Gtk.AccessibleProperty.LABEL], ["Save preset"])
        save.connect("clicked", self._save_preset)
        self.delete_btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Delete this preset")
        self.delete_btn.update_property([Gtk.AccessibleProperty.LABEL], ["Delete preset"])
        self.delete_btn.connect("clicked", self._delete_preset)
        self.preset_row.add_suffix(save)
        self.delete_btn.set_sensitive(False)
        self.preset_row.add_suffix(self.delete_btn)
        group.add(self.preset_row)
        for key, title in (("source", "Copy from"), ("destination", "Copy to"), ("backup", "Second copy (optional)")):
            row = Adw.ActionRow(title=title, subtitle="Choose a folder…", activatable=True)
            row.add_suffix(Gtk.Image(icon_name="folder-open-symbolic"))
            row.connect("activated", lambda _r, k=key: self._pick(k))
            self.rows[key] = row
            group.add(row)
            if key == "source":
                self.chosen = None        # None: every photo there that is not in the library yet
                self.photos_row = Adw.ActionRow(title="Photos", subtitle="Everything new")
                choose = Gtk.Button(label="Choose photos\u2026", valign=Gtk.Align.CENTER)
                choose.connect("clicked", lambda _b: self._choose_photos())
                self.photos_row.add_suffix(choose)
                group.add(self.photos_row)
        self.rename = Adw.EntryRow(title="Rename as ({name} {ext} {seq} {date} {year} {month} {day})", text=DEFAULT_RENAME)
        self.keywords = Adw.EntryRow(title="Keywords (comma separated)")
        self.style = Adw.ComboRow(title="Develop preset", model=Gtk.StringList.new(["None"]))
        # never remembered or part of a preset: removing originals is asked for each time
        self.move = Adw.SwitchRow(title="Move instead of copy", subtitle="Each original is removed once its copy is checked")
        group.add(self.move)
        group.add(self.rename)
        group.add(self.keywords)
        group.add(self.style)
        self.go = Gtk.Button(label="Import", css_classes=["suggested-action"], halign=Gtk.Align.END, margin_end=12, margin_bottom=12)
        self.go.connect("clicked", self._go)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(group)
        box.append(self.go)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self.styles = []
        window.engine.call("list_styles", limit=2000).add_done_callback(self._styles)
        last = self.presets.last()
        if last:
            self.preset_row.set_selected(self.presets.names().index(last) + 1)

    # -- presets --------------------------------------------------------
    def _fill_presets(self):
        self.preset_row.set_model(Gtk.StringList.new(["None"] + self.presets.names()))

    def _selected_preset(self):
        i = self.preset_row.get_selected()
        names = self.presets.names()
        return names[i - 1] if 0 < i <= len(names) else ""

    def _on_preset(self, *_a):
        name = self._selected_preset()
        self.delete_btn.set_sensitive(bool(name))
        values = self.presets.get(name) if name else None
        if not values:
            return
        for key in ("destination", "backup"):
            self.paths[key] = values[key]
            self.rows[key].set_subtitle(values[key] or "Choose a folder…")
        self.rename.set_text(values["rename"] or DEFAULT_RENAME)
        self.keywords.set_text(values["keywords"])
        self._pending_style = values["style"]
        self._apply_pending_style()

    def _apply_pending_style(self):
        want = getattr(self, "_pending_style", "")
        self.style.set_selected(self.styles.index(want) + 1 if want in self.styles else 0)

    def _current_values(self):
        sel = self.style.get_selected()
        return {"destination": self.paths["destination"], "rename": self.rename.get_text(), "backup": self.paths["backup"],
                "style": self.styles[sel - 1] if 0 < sel <= len(self.styles) else "", "keywords": self.keywords.get_text()}

    def _save_preset(self, _btn):
        name = self._selected_preset()
        if name:
            self.presets.save(name, **self._current_values())
            self.window.toast("Preset “%s” updated" % name)
            return
        dlg = Adw.AlertDialog(heading="Save preset", body="Name this set of import options")
        entry = Gtk.Entry(placeholder_text="Wedding")
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("save", "Save")
        dlg.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)

        def answered(_d, response):
            title = entry.get_text().strip()
            if response != "save" or not title:
                return
            self.presets.save(title, **self._current_values())
            self._fill_presets()
            self.preset_row.set_selected(self.presets.names().index(title) + 1)
        dlg.connect("response", answered)
        dlg.present(self)

    def _delete_preset(self, _btn):
        name = self._selected_preset()
        if name:
            self.presets.remove(name)
            self._fill_presets()
            self.preset_row.set_selected(0)

    def _styles(self, fut):
        try:
            names = [s["name"] for s in fut.result().json.get("styles", [])]
        except Exception:
            return
        GLib.idle_add(self._set_styles, names)

    def _set_styles(self, names):
        self.styles = names
        self.style.set_model(Gtk.StringList.new(["None"] + names))
        self._apply_pending_style()
        return GLib.SOURCE_REMOVE

    def set_source(self, folder):
        """Start with the folder to copy from filled in (a card that was just inserted)."""
        self.paths["source"] = folder
        self.rows["source"].set_subtitle(folder)
        self._chose(None)

    def _chose(self, paths):
        self.chosen = paths
        self.photos_row.set_subtitle("Everything new" if paths is None
                                     else "%d chosen" % len(paths))

    def _choose_photos(self):
        if not self.paths["source"]:
            self.window.toast("Choose where to copy from first")
            return
        PickPhotos(self.window.engine, self.paths["source"], self._chose, self.chosen).present(self)

    def _pick(self, key):
        dlg = Gtk.FileDialog(title=self.rows[key].get_title(), initial_folder=folders.start(self.paths[key]))

        def done(d, r):
            try:
                path = d.select_folder_finish(r).get_path()
            except GLib.Error:
                return
            self.paths[key] = path
            self.rows[key].set_subtitle(path)
            if key == "source":
                self._chose(None)
        dlg.select_folder(self.window, None, done)

    def args(self):
        sel = self.style.get_selected()
        style = self.styles[sel - 1] if sel > 0 and sel - 1 < len(self.styles) else ""
        return ingest_args(self.paths["source"], self.paths["destination"], self.rename.get_text(),
                           self.paths["backup"], style, self.keywords.get_text(), self.chosen,
                           self.move.get_active())

    def _go(self, _btn):
        if not self.paths["source"] or not self.paths["destination"]:
            self.window.toast("Choose where to copy from and to")
            return
        problem = rename_problem(self.rename.get_text())
        if problem:
            self.window.toast(problem)
            return
        args = self.args()
        self.presets.remember(self._selected_preset())
        self.close()
        self.window.toast("Importing…")

        def done(fut):
            try:
                res = fut.result()
                msg = res.text if res.is_error else summary(res.json)
            except Exception as e:
                msg = str(e)
            GLib.idle_add(self.window.ingest_done, msg)
        self.window.busy_for(self.window.engine.call("ingest_images", **args)).add_done_callback(done)

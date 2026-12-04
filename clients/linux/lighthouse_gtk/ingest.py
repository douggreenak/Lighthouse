"""Import with options: copy from a card or folder, rename, keep a second copy, apply a preset and keywords."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

DEFAULT_RENAME = "{date}/{date}_{seq}_{name}.{ext}"


def ingest_args(source, destination, rename, backup, style, keywords):
    """The ingest_images arguments for what the dialog holds; keywords are comma separated."""
    args = {"folder": source, "recursive": True, "destination": destination}
    if rename.strip():
        args["rename"] = rename.strip()
    if backup:
        args["backup"] = backup
    if style:
        args["style"] = style
    words = [w.strip() for w in keywords.split(",") if w.strip()]
    if words:
        args["keywords"] = words
    return args


def summary(result):
    """One line for the toast after an ingest."""
    imp = result.get("import", {})
    text = "Imported %d new photo%s" % (imp.get("imported", 0), "" if imp.get("imported", 0) == 1 else "s")
    if result.get("already_in_destination"):
        text += ", %d already there" % result["already_in_destination"]
    if result.get("backed_up"):
        text += ", %d backed up" % result["backed_up"]
    return text


class IngestDialog(Adw.Dialog):
    def __init__(self, window):
        super().__init__(title="Import with options", content_width=520)
        self.window = window
        self.paths = {"source": "", "destination": "", "backup": ""}
        self.rows = {}
        group = Adw.PreferencesGroup(margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        for key, title in (("source", "Copy from"), ("destination", "Copy to"), ("backup", "Second copy (optional)")):
            row = Adw.ActionRow(title=title, subtitle="Choose a folder…", activatable=True)
            row.add_suffix(Gtk.Image(icon_name="folder-open-symbolic"))
            row.connect("activated", lambda _r, k=key: self._pick(k))
            self.rows[key] = row
            group.add(row)
        self.rename = Adw.EntryRow(title="Rename as ({name} {ext} {seq} {date} {year} {month} {day})", text=DEFAULT_RENAME)
        self.keywords = Adw.EntryRow(title="Keywords (comma separated)")
        self.style = Adw.ComboRow(title="Develop preset", model=Gtk.StringList.new(["None"]))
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

    def _styles(self, fut):
        try:
            names = [s["name"] for s in fut.result().json.get("styles", [])]
        except Exception:
            return
        GLib.idle_add(self._set_styles, names)

    def _set_styles(self, names):
        self.styles = names
        self.style.set_model(Gtk.StringList.new(["None"] + names))
        return GLib.SOURCE_REMOVE

    def _pick(self, key):
        dlg = Gtk.FileDialog(title=self.rows[key].get_title())

        def done(d, r):
            try:
                path = d.select_folder_finish(r).get_path()
            except GLib.Error:
                return
            self.paths[key] = path
            self.rows[key].set_subtitle(path)
        dlg.select_folder(self.window, None, done)

    def args(self):
        sel = self.style.get_selected()
        style = self.styles[sel - 1] if sel > 0 and sel - 1 < len(self.styles) else ""
        return ingest_args(self.paths["source"], self.paths["destination"], self.rename.get_text(),
                           self.paths["backup"], style, self.keywords.get_text())

    def _go(self, _btn):
        if not self.paths["source"] or not self.paths["destination"]:
            self.window.toast("Choose where to copy from and to")
            return
        args = self.args()
        self.close()
        self.window.toast("Importing…")

        def done(fut):
            try:
                res = fut.result()
                msg = res.text if res.is_error else summary(res.json)
            except Exception as e:
                msg = str(e)
            GLib.idle_add(self.window.ingest_done, msg)
        self.window.engine.call("ingest_images", **args).add_done_callback(done)

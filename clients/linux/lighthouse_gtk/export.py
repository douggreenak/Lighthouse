"""Export dialog."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import folders, prefs  # noqa: E402
from .engine import EngineError  # noqa: E402
from .export_run import short_path  # noqa: E402

FORMATS = [("JPEG", "jpeg", True), ("PNG", "png", False), ("TIFF", "tiff", False),
           ("WebP", "webp", True), ("JPEG XL", "jxl", True), ("AVIF", "avif", True)]
HDR_FORMATS = ("jxl", "avif")
SIZES = [("Original size", 0), ("3840 px", 3840), ("2560 px", 2560), ("1920 px", 1920),
         ("1080 px", 1080)]


COLOR_SPACES = [("sRGB", ""), ("Adobe RGB", "adobe_rgb"), ("Display P3", "p3"), ("ProPhoto RGB", "prophoto")]
SHARPEN_FOR = [("Off", ""), ("Screen", "screen"), ("Matte paper", "matte"), ("Glossy paper", "glossy")]
POSITIONS = [("Bottom right", 8), ("Bottom left", 6), ("Center", 4), ("Top right", 2), ("Top left", 0)]


def export_arguments(imgids, folder, fmt, quality, long_edge, private=False, more=None, no_location=False):
    """The export_images arguments for the chosen options."""
    args = {"imgids": list(imgids), "out_dir": folder, "format": fmt}
    if quality is not None:
        args["quality"] = int(quality)
    if long_edge:
        args["width"] = args["height"] = int(long_edge)   # a bounding box, so the long edge
    if private:
        args["strip_metadata"] = True
    elif no_location:
        args["remove_location"] = True
    # name_template, color_space, sharpen_for, watermark, watermark_position, max_kb: only those chosen
    args.update({k: v for k, v in (more or {}).items() if v not in ("", None) and not (k == "max_kb" and not v)})
    if not args.get("watermark"):
        args.pop("watermark_position", None)
    return args


class ExportDialog(Adw.Dialog):
    def __init__(self, window, photos):
        super().__init__(title="Export", content_width=420)
        self.window = window
        self.photos = photos
        last = prefs.get("export") or {}
        self.folder = last.get("folder") if os.path.isabs(str(last.get("folder", ""))) else os.path.join(
            GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~"), "Lighthouse Exports")

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            description="%d photo%s will be exported with %s edits."
            % ((len(photos),) + (("", "its") if len(photos) == 1 else ("s", "their"))))
        page.add(group)

        self.saved_row = Adw.ComboRow(title="Saved settings")
        self.forget = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                                 tooltip_text="Forget these saved settings")
        self.forget.connect("clicked", lambda _b: self._forget())
        save = Gtk.Button(label="Save…", valign=Gtk.Align.CENTER, tooltip_text="Keep the settings below under a name")
        save.connect("clicked", lambda _b: self._ask_name())
        self.saved_row.add_suffix(self.forget)
        self.saved_row.add_suffix(save)
        group.add(self.saved_row)

        self.format_row = Adw.ComboRow(title="Format",
                                       model=Gtk.StringList.new([f[0] for f in FORMATS]))
        self.format_row.connect("notify::selected", self._format_changed)
        group.add(self.format_row)
        names = [f[1] for f in FORMATS]
        if last.get("format") in names:
            self.format_row.set_selected(names.index(last["format"]))

        self.quality_row = Adw.SpinRow.new_with_range(1, 100, 1)
        self.quality_row.set_title("Quality")
        self.quality_row.set_value(min(100, max(1, int(last.get("quality", 92)))))
        group.add(self.quality_row)

        self.hdr_row = Adw.SwitchRow(title="HDR", subtitle="Highlights brighter than white, for HDR screens",
                                     active=bool((last.get("more") or {}).get("hdr")))
        group.add(self.hdr_row)

        self.size_row = Adw.ComboRow(title="Longest side",
                                     model=Gtk.StringList.new([s[0] for s in SIZES]))
        group.add(self.size_row)
        edges = [s[1] for s in SIZES]
        if last.get("size") in edges:
            self.size_row.set_selected(edges.index(last["size"]))
        self._format_changed()

        self._format_changed()

        self.location_row = Adw.SwitchRow(title="Remove location", subtitle="Where the photo was taken",
                                          active=bool(last.get("no_location")))
        group.add(self.location_row)
        self.private_row = Adw.SwitchRow(title="Remove all information", subtitle="Location, camera, dates and keywords",
                                         active=bool(last.get("private")))
        group.add(self.private_row)
        more = last.get("more") or {}
        extra = Adw.ExpanderRow(title="More options", subtitle="Names, color, sharpening, watermark, size limit")

        def entry(title, key):
            row = Adw.EntryRow(title=title, text=str(more.get(key) or ""))
            extra.add_row(row)
            return row

        def combo(title, choices, key):
            row = Adw.ComboRow(title=title, model=Gtk.StringList.new([c[0] for c in choices]))
            values = [c[1] for c in choices]
            if more.get(key) in values:
                row.set_selected(values.index(more[key]))
            extra.add_row(row)
            return row

        self.name_row = entry("File names, such as {date}_{seq}", "name_template")
        self.space_row = combo("Color space", COLOR_SPACES, "color_space")
        self.sharpen_row = combo("Sharpen for", SHARPEN_FOR, "sharpen_for")
        self.watermark_row = entry("Watermark text", "watermark")
        self.position_row = combo("Watermark position", POSITIONS, "watermark_position")
        self.limit_row = Adw.SpinRow.new_with_range(0, 100000, 50)
        self.limit_row.set_title("Size limit in KB (0: none)")
        self.limit_row.set_value(int(more.get("max_kb") or 0))
        extra.add_row(self.limit_row)
        group.add(extra)

        self.folder_row = Adw.ActionRow(title="Folder", subtitle=short_path(self.folder),
                                        subtitle_lines=2)
        choose = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)
        choose.connect("clicked", self._choose_folder)
        self.folder_row.add_suffix(choose)
        group.add(self.folder_row)

        self.button = Gtk.Button(label="Export", halign=Gtk.Align.CENTER,
                                 css_classes=["suggested-action", "pill"], margin_bottom=18)
        self.button.connect("clicked", self._export)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(page)
        box.append(self.button)
        page.set_vexpand(True)

        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self._fill_saved()
        self.saved_row.connect("notify::selected", lambda *_a: self._use_saved())

    def _format_changed(self, *_a):
        if not hasattr(self, "quality_row"):
            return          # the saved format is chosen before the quality row exists
        self.quality_row.set_visible(FORMATS[self.format_row.get_selected()][2])
        if hasattr(self, "hdr_row"):
            self.hdr_row.set_visible(FORMATS[self.format_row.get_selected()][1] in HDR_FORMATS)

    def _choose_folder(self, _btn):
        dlg = Gtk.FileDialog(title="Export to folder", initial_folder=folders.start(self.folder))
        dlg.select_folder(self.window, None, self._folder_chosen)

    def _folder_chosen(self, dlg, result):
        try:
            self.folder = dlg.select_folder_finish(result).get_path()
        except GLib.Error:
            return
        self.folder_row.set_subtitle(short_path(self.folder))

    def settings(self):
        """Everything chosen here, as it is remembered and saved under a name."""
        chosen = {"format": FORMATS[self.format_row.get_selected()][1], "quality": int(self.quality_row.get_value()),
                "folder": self.folder, "size": SIZES[self.size_row.get_selected()][1],
                "private": self.private_row.get_active(), "no_location": self.location_row.get_active(),
                "more": {"name_template": self.name_row.get_text().strip(),
                         "color_space": COLOR_SPACES[self.space_row.get_selected()][1],
                         "sharpen_for": SHARPEN_FOR[self.sharpen_row.get_selected()][1],
                         "watermark": self.watermark_row.get_text().strip(),
                         "watermark_position": POSITIONS[self.position_row.get_selected()][1],
                         "max_kb": int(self.limit_row.get_value())}}
        if self.hdr_row.get_active() and chosen["format"] in HDR_FORMATS:
            chosen["more"]["hdr"] = True
        return chosen

    def apply(self, settings):
        def pick(row, values, value):
            row.set_selected(values.index(value) if value in values else 0)
        pick(self.format_row, [f[1] for f in FORMATS], settings.get("format"))
        self.quality_row.set_value(int(settings.get("quality", 92)))
        pick(self.size_row, [s[1] for s in SIZES], settings.get("size"))
        if os.path.isabs(str(settings.get("folder", ""))):
            self.folder = settings["folder"]
            self.folder_row.set_subtitle(short_path(self.folder))
        self.private_row.set_active(bool(settings.get("private")))
        self.location_row.set_active(bool(settings.get("no_location")))
        more = settings.get("more") or {}
        self.hdr_row.set_active(bool(more.get("hdr")))
        self.name_row.set_text(str(more.get("name_template") or ""))
        self.watermark_row.set_text(str(more.get("watermark") or ""))
        for row, choices, key in ((self.space_row, COLOR_SPACES, "color_space"), (self.sharpen_row, SHARPEN_FOR, "sharpen_for")):
            pick(row, [c[1] for c in choices], more.get(key, ""))
        pick(self.position_row, [c[1] for c in POSITIONS], more.get("watermark_position", POSITIONS[0][1]))
        self.limit_row.set_value(int(more.get("max_kb") or 0))

    # -- saved settings --------------------------------------------------
    def _fill_saved(self, chosen=None):
        self._saved = sorted((prefs.get("export_presets") or {}).items())
        names = [n for n, _ in self._saved]
        self._filling = True
        self.saved_row.set_model(Gtk.StringList.new(["None" if not names else "Choose…"] + names))
        self.saved_row.set_selected(names.index(chosen) + 1 if chosen in names else 0)
        self._filling = False
        self.forget.set_visible(chosen in names)

    def _use_saved(self):
        i = self.saved_row.get_selected() - 1
        if self._filling:
            return
        self.forget.set_visible(0 <= i < len(self._saved))
        if 0 <= i < len(self._saved):
            self.apply(self._saved[i][1])

    def save_as(self, name):
        name = name.strip()
        if not name:
            return
        prefs.put("export_presets", dict(prefs.get("export_presets") or {}, **{name: self.settings()}))
        self._fill_saved(name)

    def _forget(self):
        i = self.saved_row.get_selected() - 1
        if 0 <= i < len(self._saved):
            prefs.put("export_presets", {n: v for n, v in self._saved if n != self._saved[i][0]})
            self._fill_saved()

    def _ask_name(self):
        entry = Gtk.Entry(placeholder_text="Name, such as Web or Print", activates_default=True)
        dlg = Adw.AlertDialog(heading="Save export settings", body="The same name replaces what was saved under it.")
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("save", "Save")
        dlg.set_default_response("save")
        dlg.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dlg.connect("response", lambda _d, r: r == "save" and self.save_as(entry.get_text()))
        dlg.present(self)

    def _export(self, _btn):
        now = self.settings()
        args = export_arguments([p.imgid for p in self.photos], now["folder"], now["format"],
                                now["quality"] if FORMATS[self.format_row.get_selected()][2] else None,
                                now["size"], now["private"], now["more"], now["no_location"])
        prefs.put("export", now)
        # the window does the work in the background and this dialog goes away at once
        self.window.export_photos(args, self.folder)
        self.close()

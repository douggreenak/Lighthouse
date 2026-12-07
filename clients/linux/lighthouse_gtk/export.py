"""Export dialog."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402

FORMATS = [("JPEG", "jpeg", True), ("PNG", "png", False), ("TIFF", "tiff", False),
           ("WebP", "webp", True), ("JPEG XL", "jxl", True)]
SIZES = [("Original size", 0), ("3840 px", 3840), ("2560 px", 2560), ("1920 px", 1920),
         ("1080 px", 1080)]


def export_arguments(imgids, folder, fmt, quality, long_edge):
    """The export_images arguments for the chosen options."""
    args = {"imgids": list(imgids), "out_dir": folder, "format": fmt}
    if quality is not None:
        args["quality"] = int(quality)
    if long_edge:
        args["width"] = args["height"] = int(long_edge)   # a bounding box, so the long edge
    return args


class ExportDialog(Adw.Dialog):
    def __init__(self, window, photos):
        super().__init__(title="Export", content_width=420)
        self.window = window
        self.photos = photos
        self.folder = os.path.join(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
                                   or os.path.expanduser("~"), "Lighthouse Exports")

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            description="%d photo%s will be exported with their edits."
            % (len(photos), "" if len(photos) == 1 else "s"))
        page.add(group)

        self.format_row = Adw.ComboRow(title="Format",
                                       model=Gtk.StringList.new([f[0] for f in FORMATS]))
        self.format_row.connect("notify::selected", self._format_changed)
        group.add(self.format_row)

        self.quality_row = Adw.SpinRow.new_with_range(1, 100, 1)
        self.quality_row.set_title("Quality")
        self.quality_row.set_value(92)
        group.add(self.quality_row)

        self.size_row = Adw.ComboRow(title="Longest side",
                                     model=Gtk.StringList.new([s[0] for s in SIZES]))
        group.add(self.size_row)

        self.folder_row = Adw.ActionRow(title="Folder", subtitle=self.folder,
                                        subtitle_lines=1)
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

    def _format_changed(self, *_a):
        self.quality_row.set_visible(FORMATS[self.format_row.get_selected()][2])

    def _choose_folder(self, _btn):
        dlg = Gtk.FileDialog(title="Export to folder")
        dlg.select_folder(self.window, None, self._folder_chosen)

    def _folder_chosen(self, dlg, result):
        try:
            self.folder = dlg.select_folder_finish(result).get_path()
        except GLib.Error:
            return
        self.folder_row.set_subtitle(self.folder)

    def _export(self, _btn):
        _name, fmt, lossy = FORMATS[self.format_row.get_selected()]
        args = export_arguments([p.imgid for p in self.photos], self.folder, fmt,
                                self.quality_row.get_value() if lossy else None,
                                SIZES[self.size_row.get_selected()][1])
        self.button.set_sensitive(False)
        self.button.set_label("Exporting…")
        self.window.engine.call("export_images", **args).add_done_callback(
            lambda f: GLib.idle_add(self._done, f))

    def _done(self, fut):
        try:
            res = fut.result()
            info = res.json if not res.is_error else None
            message = ("Exported %d photo%s to %s" % (info["exported"],
                                                   "" if info["exported"] == 1 else "s",
                                                   self.folder)
                       if info and info.get("ok") else "Export failed: " + res.text)
        except (EngineError, ValueError, KeyError) as e:
            message = "Export failed: %s" % e
        self.window.toast(message)
        self.close()
        return GLib.SOURCE_REMOVE

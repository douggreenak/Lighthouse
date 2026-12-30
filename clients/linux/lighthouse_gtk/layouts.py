"""Photos on paper and on the web: a PDF of print layouts, which any viewer can print, and a folder holding a web
gallery, ready to put on a web host."""
import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402

LAYOUTS = (("full", "One a page"), ("two", "Two a page"), ("four", "Four a page"), ("nine", "Nine a page"),
           ("contact", "Contact sheet (20 a page)"), ("package", "Picture package (nine of each)"))
PAPERS = (("letter", "Letter"), ("a4", "A4"), ("4x6", "4 \u00d7 6 in"), ("5x7", "5 \u00d7 7 in"),
          ("8x10", "8 \u00d7 10 in"), ("11x17", "11 \u00d7 17 in"))


class _Making(Adw.Dialog):
    """A few choices, where to put it, and the making of it."""

    def __init__(self, window, imgids, title, action):
        super().__init__(title=title, content_width=420)
        self.window, self.imgids = window, imgids
        self.group = Adw.PreferencesGroup(description="%d photo%s" % (len(imgids), "" if len(imgids) == 1 else "s"))
        self.go = Gtk.Button(label=action, halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])
        self.go.connect("clicked", lambda _b: self.choose())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=18, margin_end=18,
                      margin_top=6, margin_bottom=18)
        box.append(self.group)
        box.append(self.go)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def make(self, tool, args, result):
        """Run `tool`, then open `result` with whatever the computer opens it with."""
        self.close()
        self.window.toast("Making it\u2026")
        self.window.busy_begin()

        def run():
            try:
                res = self.window.engine.call(tool, **args).result(3600)
                why = res.text if res.is_error else None
            except (EngineError, ValueError) as e:
                why = str(e)
            GLib.idle_add(done, why)

        def done(why):
            self.window.busy_end()
            if why:
                self.window.toast("Could not make it: %s" % why)
                return
            self.window.toast("Saved %s" % result)
            Gtk.FileLauncher(file=Gio.File.new_for_path(result)).launch(self.window, None, None)
        threading.Thread(target=run, daemon=True).start()


class PagesDialog(_Making):
    def __init__(self, window, imgids):
        super().__init__(window, imgids, "Print layouts", "Save as PDF\u2026")
        self.layout = Adw.ComboRow(title="Layout", model=Gtk.StringList.new([n for _k, n in LAYOUTS]))
        self.paper = Adw.ComboRow(title="Paper", model=Gtk.StringList.new([n for _k, n in PAPERS]))
        self.captions = Adw.SwitchRow(title="File names under the photos")
        for row in (self.layout, self.paper, self.captions):
            self.group.add(row)

    def args(self, path):
        return {"imgids": self.imgids, "path": path, "layout": LAYOUTS[self.layout.get_selected()][0],
                "paper": PAPERS[self.paper.get_selected()][0], "captions": self.captions.get_active()}

    def choose(self):
        def chosen(dialog, result):
            try:
                path = dialog.save_finish(result).get_path()
            except GLib.Error:
                return
            if not path.endswith(".pdf"):
                path += ".pdf"
            self.make("make_pages", self.args(path), path)
        Gtk.FileDialog(title="Save the pages", initial_name="Photos.pdf").save(self.window, None, chosen)


class GalleryDialog(_Making):
    def __init__(self, window, imgids):
        super().__init__(window, imgids, "Web gallery", "Choose a folder\u2026")
        self.name = Adw.EntryRow(title="Title")
        self.captions = Adw.SwitchRow(title="Show file names")
        self.group.add(self.name)
        self.group.add(self.captions)

    def args(self, folder):
        return {"imgids": self.imgids, "folder": folder, "title": self.name.get_text().strip(),
                "captions": self.captions.get_active()}

    def choose(self):
        def chosen(dialog, result):
            try:
                folder = dialog.select_folder_finish(result).get_path()
            except GLib.Error:
                return
            self.make("make_gallery", self.args(folder), os.path.join(folder, "index.html"))
        Gtk.FileDialog(title="An empty folder for the gallery").select_folder(self.window, None, chosen)

"""The welcome screen: recent projects, a new project, or an existing one."""
import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from . import folders, projects  # noqa: E402


class WelcomeWindow(Adw.ApplicationWindow):
    """`opened(project)` is called with the chosen Project; `legacy` is an optional older library to offer."""

    def __init__(self, app, recents, opened, legacy=None, app_id="io.github.douggreenak.Lighthouse"):
        super().__init__(application=app, title="Lighthouse", default_width=720, default_height=640)
        self.recents = recents
        self.opened = opened
        self.legacy = legacy        # a Project (path None) for a library made before projects existed, or None
        page = Adw.ToolbarView()
        page.add_top_bar(Adw.HeaderBar(show_title=False))
        clamp = Adw.Clamp(maximum_size=560, margin_top=12, margin_bottom=32, margin_start=24, margin_end=24)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER)
        head.append(Gtk.Image(icon_name=app_id, pixel_size=96))
        head.append(Gtk.Label(label="Lighthouse", css_classes=["title-1"]))
        head.append(Gtk.Label(label="Open a project or start a new one", css_classes=["dim-label"]))
        col.append(head)

        buttons = Gtk.Box(spacing=12, homogeneous=True)
        new = Gtk.Button(label="New project…", css_classes=["suggested-action", "pill"])
        new.connect("clicked", self._on_new)
        opn = Gtk.Button(label="Open project…", css_classes=["pill"])
        opn.connect("clicked", self._on_open)
        buttons.append(new)
        buttons.append(opn)
        col.append(buttons)

        self.group = Adw.PreferencesGroup(title="Recent projects")
        col.append(self.group)
        self.toast = Adw.ToastOverlay()
        scroller = Gtk.ScrolledWindow(child=col, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        clamp.set_child(scroller)
        self.toast.set_child(clamp)
        page.set_content(self.toast)
        self.set_content(page)
        self._rows = []
        self.refresh()

    def refresh(self):
        for row in self._rows:
            self.group.remove(row)
        self._rows = []
        items = self.recents.items()
        if self.legacy is not None and not any(i["path"] == self.legacy.path for i in items):
            row = Adw.ActionRow(title="Previous library", subtitle=self.legacy.configdir, activatable=True)
            row.add_prefix(Gtk.Image(icon_name="folder-symbolic"))
            row.connect("activated", lambda _r: self.opened(self.legacy))
            self._add(row)
        for item in items:
            row = Adw.ActionRow(title=GLib.markup_escape_text(item["name"]), activatable=True,
                                subtitle="%s · %s" % (GLib.markup_escape_text(item["path"]),
                                                      projects.ago(item.get("opened", 0))))
            row.add_prefix(Gtk.Image(icon_name="image-x-generic-symbolic"))
            rm = Gtk.Button(icon_name="list-remove-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                            tooltip_text="Remove from this list (the project stays on disk)")
            rm.update_property([Gtk.AccessibleProperty.LABEL], ["Remove %s from recent projects" % item["name"]])
            rm.connect("clicked", lambda _b, p=item["path"]: (self.recents.remove(p), self.refresh()))
            row.add_suffix(rm)
            row.connect("activated", lambda _r, p=item["path"]: self.open_path(p))
            self._add(row)
        self.group.set_visible(bool(self._rows))

    def _add(self, row):
        self.group.add(row)
        self._rows.append(row)

    # -- choosing ---------------------------------------------------------
    def _filters(self):
        flt = Gtk.FileFilter(name="Lighthouse projects")
        flt.add_pattern("*" + projects.EXTENSION)
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        return store, flt

    def _start(self):
        """Beside the last project, else in the pictures."""
        return folders.start(*(os.path.dirname(i["path"]) for i in self.recents.items()[:1]))

    def _on_new(self, _b):
        dlg = Gtk.FileDialog(title="Where should the project be saved?", accept_label="Create",
                             initial_name="Untitled" + projects.EXTENSION, initial_folder=self._start())
        store, flt = self._filters()
        dlg.set_filters(store)
        dlg.set_default_filter(flt)
        dlg.save(self, None, self._new_chosen)

    def _new_chosen(self, dlg, result):
        try:
            path = dlg.save_finish(result).get_path()
        except GLib.Error:
            return
        try:
            project = projects.create(path)
        except projects.ProjectError as e:
            self.toast.add_toast(Adw.Toast(title=str(e)))
            return
        self.opened(project)

    def _on_open(self, _b):
        dlg = Gtk.FileDialog(title="Open a project", accept_label="Open", initial_folder=self._start())
        store, flt = self._filters()
        dlg.set_filters(store)
        dlg.set_default_filter(flt)
        dlg.open(self, None, self._open_chosen)

    def _open_chosen(self, dlg, result):
        try:
            path = dlg.open_finish(result).get_path()
        except GLib.Error:
            return
        self.open_path(path)

    def open_path(self, path):
        if projects.is_network_path(path, resolve=False):
            # reading the project file from a share can take a while (or never end, if the share is away)
            def work():
                try:
                    project, err = projects.load(path), None
                except projects.ProjectError as e:
                    project, err = None, e
                GLib.idle_add(self._loaded, path, project, err)
            self.toast.add_toast(Adw.Toast(title="Reading the project from the network share…", timeout=3))
            threading.Thread(target=work, daemon=True).start()
            return
        try:
            self._loaded(path, projects.load(path), None)
        except projects.ProjectError as e:
            self._loaded(path, None, e)

    def _loaded(self, path, project, err):
        if err is not None:
            self.toast.add_toast(Adw.Toast(title=str(err)))
            if not projects.is_network_path(path, resolve=False) and not projects.has_local_copy(path) \
                    and not os.path.exists(path):
                self.recents.remove(path)
                self.refresh()
            return False
        self.opened(project)
        return False

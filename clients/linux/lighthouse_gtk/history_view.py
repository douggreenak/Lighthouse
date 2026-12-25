"""The history button: every step of a photo's edit, to go back to, and versions saved by name."""
from gi.repository import GLib, Gtk

from .engine import EngineError


class HistoryButton(Gtk.MenuButton):
    def __init__(self, editor):
        super().__init__(icon_name="document-open-recent-symbolic", tooltip_text="History and saved versions")
        self.update_property([Gtk.AccessibleProperty.LABEL], ["History and saved versions"])
        self.editor = editor
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        scroll = Gtk.ScrolledWindow(child=self.box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    propagate_natural_height=True, max_content_height=480, width_request=270)
        self.set_popover(Gtk.Popover(child=scroll))
        self.get_popover().connect("show", lambda _p: self.load())

    def load(self):
        self.editor._flush_commit()
        fut = self.editor.engine.call("list_history", imgid=self.editor.photo.imgid)

        def done(f):
            try:
                res = f.result()
                data = None if res.is_error else res.json
            except (EngineError, ValueError):
                data = None
            GLib.idle_add(self.show_history, data)

        fut.add_done_callback(done)

    def show_history(self, data):
        while (child := self.box.get_first_child()) is not None:
            self.box.remove(child)
        if data is None:
            self.box.append(Gtk.Label(label="Could not read the history"))
            return GLib.SOURCE_REMOVE
        self._heading("Saved versions")
        for name in data["versions"]:
            row = Gtk.Box()
            row.append(self._row(name, lambda name=name: self.editor.change_history(action="restore", name=name),
                                 hexpand=True))
            gone = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Delete this saved version",
                              css_classes=["flat"])
            gone.update_property([Gtk.AccessibleProperty.LABEL], ["Delete " + name])
            gone.connect("clicked", lambda _b, name=name: self.delete(name))
            row.append(gone)
            self.box.append(row)
        entry = Gtk.Entry(placeholder_text="Name this version, then Enter")
        entry.connect("activate", lambda e: self.save(e.get_text()))
        self.box.append(entry)
        self._heading("History")
        steps = data["steps"]
        for i in range(len(steps) - 1, -1, -1):        # newest first
            row = self._row(steps[i]["name"], lambda end=steps[i]["end"]: self.editor.change_history(action="go", end=end))
            if i == data["current"]:
                # not "suggested-action": on a flat button that is white text on the popover's own white
                line = Gtk.Box(spacing=8)
                name = row.get_child()
                row.set_child(line)
                name.set_hexpand(True)
                line.append(name)
                line.append(Gtk.Image(icon_name="object-select-symbolic", tooltip_text="The photo as it is now"))
            elif i > data["current"]:
                row.add_css_class("dim-label")         # stepped back over: still there to return to
            self.box.append(row)
        self.box.append(self._row("As imported", self.editor.reset_photo))
        return GLib.SOURCE_REMOVE

    def _heading(self, text):
        self.box.append(Gtk.Label(label=text, xalign=0, css_classes=["heading"], margin_top=6))

    def _row(self, text, action, hexpand=False):
        row = Gtk.Button(child=Gtk.Label(label=text, xalign=0), css_classes=["flat"], hexpand=hexpand)

        def clicked(_b):
            self.popdown()
            action()

        row.connect("clicked", clicked)
        return row

    def save(self, name):
        if name.strip():
            self._then_reload(self.editor.engine.call("change_history", imgid=self.editor.photo.imgid,
                                                      action="save", name=name.strip()))

    def delete(self, name):
        self._then_reload(self.editor.engine.call("change_history", imgid=self.editor.photo.imgid,
                                                  action="delete", name=name))

    def _then_reload(self, fut):
        def done(f):
            try:
                res = f.result()
                said = res.text if res.is_error else None
            except EngineError as e:
                said = str(e)
            GLib.idle_add(lambda: (self.editor.status.set_text(said) if said else self.load()) and False)

        fut.add_done_callback(done)

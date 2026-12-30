"""The People window: faces found on this computer, grouped by who they look like. A name given to a group becomes the
keyword people|name on its photos, so a person's photos are found the same way as anything else."""
import base64
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402

AT_A_TIME = 4             # photos looked at per call: the engine serves thumbnails in between
MOST_ROWS = 200


class PeopleDialog(Adw.Dialog):
    """`show(tag)` shows the photos with that keyword, `changed()` follows a new or removed name."""

    def __init__(self, engine, show, changed):
        super().__init__(title="People", content_width=560, content_height=620)
        self.engine, self.show_photos, self.changed = engine, show, changed
        self.closed_by_user = False
        self.connect("closed", lambda _d: setattr(self, "closed_by_user", True))
        self.said = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.bar = Gtk.ProgressBar(visible=False)
        self.get = Gtk.Button(label="Download", halign=Gtk.Align.CENTER, visible=False,
                              css_classes=["pill", "suggested-action"])
        self.get.connect("clicked", lambda _b: self._work(download=True))
        waiting = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, valign=Gtk.Align.CENTER,
                          margin_start=32, margin_end=32)
        for w in (self.said, self.bar, self.get):
            waiting.append(w)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"],
                                valign=Gtk.Align.START, margin_start=12, margin_end=12, margin_top=12, margin_bottom=12)
        self.pages = Gtk.Stack()
        self.pages.add_named(waiting, "waiting")
        self.pages.add_named(Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER), "list")
        view = Adw.ToolbarView(content=self.pages)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self.groups = []
        self._work()

    def _ask(self, **args):
        res = self.engine.call("faces", **args).result(3600)
        if res.is_error:
            raise EngineError(res.text)
        return res.json

    def _say(self, text, fraction=None, download=False):
        self.said.set_text(text)
        self.bar.set_visible(fraction is not None)
        self.bar.set_fraction(fraction or 0)
        self.get.set_visible(download)
        self.pages.set_visible_child_name("waiting")

    def _work(self, download=False):
        """Look at the photos not looked at yet, then show who is in them."""
        self._say("Downloading the face models…" if download else "Looking for faces…")

        def run():
            try:
                if download:
                    self._ask(action="download")
                elif not self._ask(action="status")["ready"]:
                    GLib.idle_add(self._say, "Lighthouse can find the faces in your photos and group them by person. "
                                  "This happens on this computer: nothing is sent anywhere. It needs two small models "
                                  "(37 MB), downloaded once.", None, True)
                    return
                res = self.engine.call("list_images").result(120)
                if res.is_error:
                    raise EngineError(res.text)
                ids = [im["imgid"] for im in res.json]
                for start in range(0, len(ids), AT_A_TIME):
                    if self.closed_by_user:
                        return
                    GLib.idle_add(self._say, "Looking for faces: %d of %d photos" % (start, len(ids)),
                                  start / len(ids))
                    self._ask(action="scan", imgids=ids[start:start + AT_A_TIME])
                groups = self._ask(action="groups")
                GLib.idle_add(self._filled, groups)
            except (EngineError, ValueError, KeyError) as e:
                GLib.idle_add(self._say, "Could not look for faces: %s" % e)
        threading.Thread(target=run, daemon=True).start()

    def _filled(self, groups):
        self.groups = groups
        while (row := self.list.get_first_child()) is not None:
            self.list.remove(row)
        if not groups:
            self._say("No faces were found in these photos.")
            return
        for group in groups[:MOST_ROWS]:
            self.list.append(self._row(group))
        self.pages.set_visible_child_name("list")

    def _row(self, group):
        box = Gtk.Box(spacing=8, margin_top=8, margin_bottom=8, margin_start=10, margin_end=10)
        faces = Gtk.Box(spacing=4)
        for face in [f for f in group["faces"] if "thumb" in f][:3]:
            picture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(base64.b64decode(face["thumb"])))
            faces.append(Gtk.Image(paintable=picture, pixel_size=56))
        faces.set_size_request(3 * 56 + 8, -1)
        box.append(faces)
        photos = len({f["imgid"] for f in group["faces"]})
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        name = Gtk.Entry(text=group["name"], placeholder_text="Who is this?", hexpand=True)
        name.update_property([Gtk.AccessibleProperty.LABEL], ["Name of this person"])
        ids = [f["face"] for f in group["faces"]]
        name.connect("activate", lambda e: self._name(ids, e.get_text().strip()))
        col.append(name)
        col.append(Gtk.Label(label="%d photo%s" % (photos, "" if photos == 1 else "s"), xalign=0,
                             css_classes=["caption", "dim-label"]))
        box.append(col)
        show = Gtk.Button(label="Show", valign=Gtk.Align.CENTER, sensitive=bool(group["name"]),
                          tooltip_text="Show this person's photos" if group["name"] else "Give a name first")
        show.connect("clicked", lambda _b: (self.close(), self.show_photos("people|" + group["name"])))
        box.append(show)
        return Gtk.ListBoxRow(child=box, activatable=False)

    def _name(self, faces, name):
        def run():
            try:
                self._ask(action="name", faces=faces, name=name)
                groups = self._ask(action="groups")
            except EngineError as e:
                GLib.idle_add(self._say, "Could not save the name: %s" % e)
                return
            GLib.idle_add(self._filled, groups)
            GLib.idle_add(self.changed)
        threading.Thread(target=run, daemon=True).start()

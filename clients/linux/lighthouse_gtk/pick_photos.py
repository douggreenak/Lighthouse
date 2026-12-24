"""Choose which photos of a card or folder to import, from their pictures."""
import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango  # noqa: E402

from .engine import EngineError  # noqa: E402


class PickPhotos(Adw.Dialog):
    """`chosen(paths)` receives the files to import. Photos already in the library start unticked."""

    def __init__(self, engine, folder, chosen, before=None):
        super().__init__(title="Choose photos", content_width=760, content_height=600)
        self.engine, self.chosen, self.before = engine, chosen, before
        self.ticks = {}            # path -> (check box, picture)
        self._open = True
        self.connect("closed", lambda *_a: setattr(self, "_open", False))

        head = Adw.HeaderBar()
        for label, on in (("All", True), ("None", False)):
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _b, on=on: self.tick_all(on))
            head.pack_start(b)
        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=8, homogeneous=True,
                                max_children_per_line=8, valign=Gtk.Align.START, margin_top=8, margin_bottom=8,
                                margin_start=8, margin_end=8)
        self.note = Gtk.Label(label="Reading\u2026", margin_top=24)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(self.note)
        body.append(self.flow)
        self.use = Gtk.Button(label="Use these photos", halign=Gtk.Align.END, css_classes=["suggested-action"],
                              margin_top=8, margin_bottom=12, margin_end=12, sensitive=False)
        self.use.connect("clicked", self._use)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=body, vexpand=True))
        view.add_top_bar(head)
        view.add_bottom_bar(self.use)
        self.set_child(view)
        fut = engine.call("source_files", folder=folder, recursive=True)
        fut.add_done_callback(lambda f: GLib.idle_add(self._listed, f))

    def _listed(self, fut):
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
        except EngineError as e:
            self.note.set_text(str(e))
            return False
        files = res.json
        self.note.set_visible(not files)
        self.note.set_text("There are no photos in this folder.")
        for f in files:
            path = f["path"]
            tick = Gtk.CheckButton(active=path in self.before if self.before is not None else not f["in_library"])
            tick.connect("toggled", lambda *_a: self._count())
            picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, width_request=160, height_request=120,
                                  opacity=0.45 if f["in_library"] else 1.0)
            name = os.path.basename(path)
            label = Gtk.Label(label=name + (" (in library)" if f["in_library"] else ""),
                              ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=18, css_classes=["caption"])
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            box.append(picture)
            box.append(label)
            tick.set_child(box)
            tick.update_property([Gtk.AccessibleProperty.LABEL], [label.get_label()])
            self.ticks[path] = (tick, picture)
            self.flow.append(tick)
        self._count()
        threading.Thread(target=self._pictures, args=([f["path"] for f in files],), daemon=True).start()
        return False

    def _pictures(self, paths):
        # one at a time, so closing the window stops the reading at once and the engine stays free for other things
        for path in paths:
            if not self._open:
                return
            try:
                res = self.engine.call("source_thumbnail", path=path, size=200).result(60)
            except EngineError:
                return
            if not res.is_error:
                GLib.idle_add(self._show, path, res.image_bytes)

    def _show(self, path, data):
        self.ticks[path][1].set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        return False

    def picked(self):
        return [p for p, (tick, _picture) in self.ticks.items() if tick.get_active()]

    def tick_all(self, on):
        for tick, _picture in self.ticks.values():
            tick.set_active(on)

    def _count(self):
        n = len(self.picked())
        self.use.set_label("Use %d photo%s" % (n, "" if n == 1 else "s"))
        self.use.set_sensitive(n > 0)

    def _use(self, _btn):
        self.chosen(self.picked())
        self.close()

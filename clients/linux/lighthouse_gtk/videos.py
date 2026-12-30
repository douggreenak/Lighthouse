"""The Videos window: the video files beside the project's photos, played by the computer's own player. They are
never developed, so there is nothing here but finding them again."""
import datetime
import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402

MOST_ROWS = 500


class VideosDialog(Adw.Dialog):
    def __init__(self, engine, window):
        super().__init__(title="Videos", content_width=560, content_height=580)
        self.window = window
        self.said = Gtk.Label(label="Looking for videos…", wrap=True, margin_start=32, margin_end=32,
                              justify=Gtk.Justification.CENTER)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"],
                                valign=Gtk.Align.START, margin_start=12, margin_end=12, margin_top=12, margin_bottom=12)
        self.pages = Gtk.Stack()
        self.pages.add_named(self.said, "said")
        self.pages.add_named(Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER), "list")
        view = Adw.ToolbarView(content=self.pages)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        fut = engine.call("list_videos")

        def work():
            try:
                res = fut.result(120)
                if res.is_error:
                    raise EngineError(res.text)
                GLib.idle_add(self._filled, res.json)
            except (EngineError, ValueError) as e:
                GLib.idle_add(self.said.set_text, "Could not look for videos: %s" % e)
        threading.Thread(target=work, daemon=True).start()

    def _filled(self, videos):
        if not videos:
            self.said.set_text("No videos were found. Videos in the folders of your photos are listed here, and "
                               "\u201cImport with copy\u201d brings them over from a card.")
            return
        for video in sorted(videos, key=lambda v: -v["modified"])[:MOST_ROWS]:
            path = video["path"]
            row = Adw.ActionRow(title=GLib.markup_escape_text(os.path.basename(path)),
                                subtitle=GLib.markup_escape_text("%s \u00b7 %.0f MB \u00b7 %s" % (
                                    datetime.date.fromtimestamp(video["modified"]).isoformat(), video["size"] / 1e6,
                                    os.path.basename(os.path.dirname(path)))))
            row.add_prefix(Gtk.Image(icon_name="video-x-generic-symbolic"))
            play = Gtk.Button(label="Play", valign=Gtk.Align.CENTER)
            play.connect("clicked", lambda _b, p=path: self._play(p))
            row.add_suffix(play)
            row.set_activatable_widget(play)
            self.list.append(row)
        self.pages.set_visible_child_name("list")

    def _play(self, path):
        launcher = Gtk.FileLauncher(file=Gio.File.new_for_path(path))

        def launched(source, result):
            try:
                source.launch_finish(result)
            except GLib.Error as e:
                self.window.toast("Could not play it: %s" % e.message)
        launcher.launch(self.window, None, launched)

"""Photos whose folder is not where the project says: the project was opened on another computer, a drive has another
letter, a folder was moved. One window lists every folder that cannot be found and lets the user say where each one is
now (or one folder that holds them all), then asks the engine to relink them."""
import os
import re
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402


def missing_rolls(rolls):
    """The film rolls (as list_film_rolls gives them) with photos whose folder cannot be found. Looks at the disk: run it on
    a thread, a folder on a share that is away can take a while to answer."""
    return [r for r in rolls if r.get("images") and not r.get("in_project") and not os.path.isdir(r.get("folder") or "")]


def last_part(folder):
    """The name of the last folder in a path from any system (a Windows path read on Linux has backslashes)."""
    parts = [p for p in re.split(r"[\\/]+", folder or "") if p]
    return parts[-1] if parts else ""


class RelinkDialog(Adw.Dialog):
    def __init__(self, window, rolls):
        super().__init__(title="Photos not found", content_width=620, content_height=480)
        self.window = window
        self.rolls = rolls
        self.rows = {}
        self.changed = False
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=12, margin_start=16, margin_end=16)
        note = Gtk.Label(wrap=True, xalign=0, label="This project was made on another computer, or the photos have been moved. "
                         "The edits are safe in the project; Lighthouse only needs to know where the photos are now.")
        box.append(note)
        group = Adw.PreferencesGroup()
        for r in rolls:
            row = Adw.ActionRow(title=GLib.markup_escape_text(r.get("name") or last_part(r["folder"]) or r["folder"]),
                                subtitle=GLib.markup_escape_text("%s  ·  %d photo%s" % (r["folder"], r["images"], "" if r["images"] == 1 else "s")))
            row.set_subtitle_lines(2)
            btn = Gtk.Button(label="Locate…", valign=Gtk.Align.CENTER, tooltip_text="Pick the folder these photos are in now")
            btn.connect("clicked", lambda _b, r=r: self._locate(r))
            row.add_suffix(btn)
            row.btn = btn
            group.add(row)
            self.rows[r["film_roll"]] = row
        scroll = Gtk.ScrolledWindow(vexpand=True, child=group, hscrollbar_policy=Gtk.PolicyType.NEVER)
        box.append(scroll)
        bar = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        if len(rolls) > 1:
            every = Gtk.Button(label="They are all in one folder…", tooltip_text="Pick the folder that holds the folders of all these photos")
            every.connect("clicked", lambda _b: self._locate_all())
            bar.append(every)
        self.done_btn = Gtk.Button(label="Not now", css_classes=["suggested-action"])
        self.done_btn.connect("clicked", lambda _b: self.close())
        bar.append(self.done_btn)
        box.append(bar)
        self.set_child(box)
        self.connect("closed", lambda _d: self.changed and self.window.refresh())

    def _relink(self, roll, folder, quiet=False):
        """Ask the engine; the answer comes back on the main loop as (roll, ok, text)."""
        fut = self.window.engine.call("relink_film_roll", film_roll=roll["film_roll"], folder=folder)

        def work():
            try:
                res = fut.result(120)
                ok, text = (not res.is_error), (res.text if res.is_error else "%d of %d photos found in %s" % (
                    res.json["found"], res.json["images"], folder))
            except EngineError as e:
                ok, text = False, str(e)
            GLib.idle_add(self._relinked, roll, ok, text, quiet)
        threading.Thread(target=work, daemon=True).start()

    def _relinked(self, roll, ok, text, quiet):
        row = self.rows.get(roll["film_roll"])
        if row is None:
            return GLib.SOURCE_REMOVE
        if ok:
            self.changed = True
            row.set_subtitle(GLib.markup_escape_text(text))
            row.btn.set_visible(False)
            row.add_prefix(Gtk.Image(icon_name="emblem-ok-symbolic"))
            del self.rows[roll["film_roll"]]
            if not self.rows:
                self.done_btn.set_label("Done")
        elif not quiet:
            self.window.toast(text)
        return GLib.SOURCE_REMOVE

    def _pick(self, title, then):
        picker = Gtk.FileDialog(title=title)

        def chosen(d, r):
            try:
                path = d.select_folder_finish(r).get_path()
            except GLib.Error:
                return
            then(path)
        picker.select_folder(self.window, None, chosen)

    def _locate(self, roll):
        self._pick("Where are the photos of %s now?" % (roll.get("name") or last_part(roll["folder"])),
                   lambda path: self._relink(roll, path))

    def _locate_all(self):
        def got(parent):
            """Each missing folder is looked for by its own name inside the folder picked (or the folder itself, for one)."""
            for r in list(self.rolls):
                if r["film_roll"] not in self.rows:
                    continue
                name = last_part(r["folder"])
                for candidate in (os.path.join(parent, name), parent):
                    if os.path.isdir(candidate):
                        self._relink(r, candidate, quiet=True)
                        break
        self._pick("Which folder holds the folders of these photos?", got)


def check_and_ask(window, rolls):
    """After the sidebar is filled: find the rolls that are not there (on a thread) and, if any, say so. Marks them in the sidebar."""
    def work():
        gone = missing_rolls(rolls)
        GLib.idle_add(window._missing_found, gone)
    threading.Thread(target=work, daemon=True).start()

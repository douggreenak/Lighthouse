"""Folders of photos that cannot be reached or found: a network share or drive that is away, a project opened on another
computer, a folder that was moved. The engine is asked every few seconds how the folders are, so the window can say when
one goes and when it is back; and one window lists those that are not there and lets the user say where each one is now
(or one folder that holds them all), then asks the engine to relink them."""
import os
import re
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402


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
        note = Gtk.Label(wrap=True, xalign=0, label="The edits are safe in the project. If these photos are on a network share "
                         "or a drive, connect it and they come back by themselves. If they have moved (another computer, "
                         "another drive letter, a new folder), say where they are now; folders that moved together are "
                         "found together.")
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
        self.connect("closed", lambda _d: self.changed and self.window.folders_relinked())

    def _relink(self, roll, folder, quiet=False):
        """Ask the engine; the answer comes back on the main loop as (roll, ok, text)."""
        fut = self.window.engine.call("relink_film_roll", film_roll=roll["film_roll"], folder=folder)

        def work():
            also = []
            try:
                res = fut.result(120)
                ok, text = (not res.is_error), (res.text if res.is_error else "%d of %d photos found in %s" % (
                    res.json["found"], res.json["images"], folder))
                if ok:
                    also = res.json.get("also", [])
            except EngineError as e:
                ok, text = False, str(e)
            GLib.idle_add(self._relinked, roll, ok, text, also, quiet)
        threading.Thread(target=work, daemon=True).start()

    def _found(self, film_roll, text):
        row = self.rows.pop(film_roll, None)
        if row is None:
            return
        row.set_subtitle(GLib.markup_escape_text(text))
        row.btn.set_visible(False)
        row.add_prefix(Gtk.Image(icon_name="emblem-ok-symbolic"))
        if not self.rows:
            self.done_btn.set_label("Done")

    def _relinked(self, roll, ok, text, also, quiet):
        if roll["film_roll"] not in self.rows:
            return GLib.SOURCE_REMOVE
        if ok:
            self.changed = True
            self._found(roll["film_roll"], text)
            for other in also:
                self._found(other, "found with it")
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


CHECK_SECONDS = 6


class FolderWatch:
    """Asks the engine for the state of every folder, one question at a time, and hands the answer to
    `window._folders_seen`."""

    def __init__(self, window):
        self.window = window
        self._asking = False
        self._timer = GLib.timeout_add_seconds(CHECK_SECONDS, self._tick)

    def _tick(self):
        self.ask()
        return GLib.SOURCE_CONTINUE

    def ask(self):
        if self._asking or self.window.engine is None or not self.window.engine.alive:
            return
        self._asking = True
        self.window.engine.call("folder_status").add_done_callback(lambda f: GLib.idle_add(self._answered, f))

    def _answered(self, fut):
        self._asking = False
        try:
            res = fut.result()
            rows = None if res.is_error else res.json
        except (EngineError, ValueError):
            rows = None
        if rows is not None and self._timer:
            self.window._folders_seen(rows)
        return GLib.SOURCE_REMOVE

    def stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0


def summary(rows):
    """The banner's sentence for folder_status rows, or "" when every folder is there."""
    away = [last_part(r["folder"]) or r["folder"] for r in rows if r["state"] == "offline"]
    gone = [r for r in rows if r["state"] == "missing"]
    if away:
        names = ", ".join(away[:3]) + (" and %d more" % (len(away) - 3) if len(away) > 3 else "")
        return ("Network share or drive disconnected (%s). Ratings and flags still work, and edits are saved and "
                "applied when it is back." % names)
    if len(gone) == 1:
        return "The photos in %s were moved or deleted." % (last_part(gone[0]["folder"]) or gone[0]["folder"])
    if gone:
        return "%d folders of photos were moved or deleted." % len(gone)
    return ""

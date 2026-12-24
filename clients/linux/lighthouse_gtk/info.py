"""Title, caption, creator, copyright and keywords of the selected photos."""
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import prefs  # noqa: E402
from .engine import EngineError  # noqa: E402

FIELDS = [("title", "Title"), ("caption", "Caption"), ("creator", "Creator"), ("copyright", "Copyright")]


def split_keywords(text):
    """The keywords in a line such as "sea, Places|Alaska"."""
    return list(dict.fromkeys(k.strip() for k in text.split(",") if k.strip()))


def changes(before, after):
    """(fields to set, keywords to add, keywords to remove) between what was shown and what was saved."""
    fields = {k: after[k] for k, _ in FIELDS if after[k] != before.get(k, "")}
    old, new = before.get("keywords", []), after["keywords"]
    return fields, [k for k in new if k not in old], [k for k in old if k not in new]


def open_info(window, photos):
    ids = [p.imgid for p in photos]
    fut = window.engine.call("get_info", imgids=ids)

    def work():
        try:
            info = fut.result(60).json
        except (EngineError, ValueError) as e:
            GLib.idle_add(window.toast, str(e))
            return
        GLib.idle_add(lambda: InfoDialog(window, ids, info).present(window))
    threading.Thread(target=work, daemon=True).start()


class InfoDialog(Adw.Dialog):
    def __init__(self, window, ids, info):
        super().__init__(title="Information", content_width=460)
        self.window, self.ids, self.info = window, ids, info
        many = len(ids) > 1
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(description="%d photos: a field you leave alone stays as each photo has it, and "
                                     "only the keywords they all share are listed." % len(ids) if many else None)
        page.add(group)
        self.rows = {}
        for key, title in FIELDS:
            mixed = key in info.get("mixed", [])
            row = Adw.EntryRow(title=title + (" (differs between photos)" if mixed else ""), text=info.get(key, ""))
            row.connect("entry-activated", self._save)
            group.add(row)
            self.rows[key] = row
        # the creator and copyright last saved, so they are typed once
        usual = prefs.get("usual_owner") or {}
        if usual:
            mine = Gtk.Button(label="Fill in my creator and copyright", halign=Gtk.Align.START, css_classes=["flat"],
                              tooltip_text=" / ".join(v for v in usual.values() if v))

            def fill(_b):
                for key, value in usual.items():
                    if key in self.rows and value:
                        self.rows[key].set_text(value)
            mine.connect("clicked", fill)
            group.add(mine)
        self.keywords = Adw.EntryRow(title="Keywords, separated by commas", text=", ".join(info.get("keywords", [])))
        self.keywords.connect("entry-activated", self._save)
        group.add(self.keywords)

        button = Gtk.Button(label="Save", halign=Gtk.Align.CENTER, css_classes=["suggested-action", "pill"],
                            margin_bottom=18)
        button.connect("clicked", self._save)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(page)
        box.append(button)
        page.set_vexpand(True)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def _save(self, _w):
        after = {key: self.rows[key].get_text().strip() for key, _ in FIELDS}
        after["keywords"] = split_keywords(self.keywords.get_text())
        fields, add, remove = changes(self.info, after)
        self.close()
        owner = {k: after[k] for k in ("creator", "copyright") if fields.get(k)}
        if owner:
            prefs.put("usual_owner", dict(prefs.get("usual_owner") or {}, **owner))
        if not (fields or add or remove):
            return
        calls = []
        if fields:
            calls.append(("set_info", dict(fields, imgids=self.ids)))
        if add:
            calls.append(("tag_images", {"imgids": self.ids, "tags": add}))
        if remove:
            calls.append(("tag_images", {"imgids": self.ids, "tags": remove, "remove": True}))
        futs = [self.window.engine.call(tool, **args) for tool, args in calls]

        def work():
            try:
                failed = next((r.text for r in (f.result(120) for f in futs) if r.is_error), None)
            except EngineError as e:
                failed = str(e)
            GLib.idle_add(self.window.toast, failed or "Saved")
            GLib.idle_add(self.window.refresh)
        threading.Thread(target=work, daemon=True).start()

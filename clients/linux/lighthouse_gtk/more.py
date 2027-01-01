"""Turning and mirroring, Previous and Sync, export again, auto advance and lights out, for the library window."""
import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import folders, prefs, screen_color  # noqa: E402
from . import info as info_dialog  # noqa: E402
from . import preset_list  # noqa: E402
from .people import PeopleDialog  # noqa: E402
from .videos import VideosDialog  # noqa: E402
from .second_screen import SecondScreen  # noqa: E402
from .layouts import GalleryDialog, PagesDialog  # noqa: E402
from .engine import EngineError  # noqa: E402
from .export import export_arguments  # noqa: E402
from .settings import stack_from_history  # noqa: E402

TRANSFORMS = (("rotate-left", "rotate_left", "Rotate left (Ctrl+[)"),
              ("rotate-right", "rotate_right", "Rotate right (Ctrl+])"),
              ("flip-horizontal", "flip_horizontal", "Flip horizontally"),
              ("flip-vertical", "flip_vertical", "Flip vertically"),
              ("lens-on", "lens_on", "Correct for the lens"), ("lens-off", "lens_off", "Remove lens correction"))


def transform_menu():
    menu = Gio.Menu()
    for name, _op, label in TRANSFORMS:
        menu.append(label, "win." + name)
    return menu


class MoreActions:
    previous_photo = None       # the photo the editor showed before this one

    def setup_more_actions(self):
        for name, op, _label in TRANSFORMS:
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", lambda _a, _p, op=op: self.transform(op))
            self.add_action(act)
        for name, handler in (("export-again", self.export_again), ("previous-settings", self.apply_previous),
                              ("sync-settings", self.sync_settings), ("match-exposure", self.match_exposure),
                              ("apply-preset", self.apply_preset), ("lights-out", self.lights_out),
                              ("virtual-copy", self.make_virtual_copy), ("ai-denoise", self.ask_denoise), ("ai-enlarge", self.ask_enlarge), ("people", self.show_people), ("keep-here", lambda: self.offline_copies(True)), ("drop-copy", lambda: self.offline_copies(False)), ("second-screen", self.second_screen), ("print-layouts", self.print_layouts), ("web-gallery", self.web_gallery), ("videos", self.show_videos), ("edit-external", self.edit_in_another_app), ("info", self.edit_info), ("rename-photos", self.ask_rename), ("move-photos", self.ask_move), ("capture-time", self.ask_capture_time)):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", lambda _a, _p, h=handler: h())
            self.add_action(act)
        advance = Gio.SimpleAction.new_stateful("auto-advance", None,
                                                GLib.Variant.new_boolean(bool(prefs.get("auto_advance"))))

        def toggle(act, _param):
            on = not act.get_state().get_boolean()
            act.set_state(GLib.Variant.new_boolean(on))
            prefs.put("auto_advance", on)
            self.toast("Auto advance is %s" % ("on" if on else "off"))

        advance.connect("activate", toggle)
        self.add_action(advance)
        watch = Gio.SimpleAction.new_stateful("watch-folder", None, GLib.Variant.new_boolean(False))
        watch.connect("activate", lambda act, _param: self.stop_watching() if act.get_state().get_boolean() else self.ask_watch())
        self.add_action(watch)

    # -- a watched folder: what arrives there shows up by itself. until Lighthouse is closed --
    _watched = None
    _watch_new = 0

    def ask_watch(self):
        dlg = Gtk.FileDialog(title="Watch a folder for new photos", initial_folder=folders.start())

        def chosen(d, r):
            try:
                self.watch_folder(d.select_folder_finish(r).get_path())
            except GLib.Error:
                pass
        dlg.select_folder(self, None, chosen)

    def watch_folder(self, folder, every=4):
        self.stop_watching()
        self._watched, self._watch_look = folder, None
        self.lookup_action("watch-folder").set_state(GLib.Variant.new_boolean(True))
        self.toast("Watching %s for new photos" % os.path.basename(folder))
        self._watch_timer = GLib.timeout_add_seconds(every, self._watch_tick)
        self._watch_tick()

    def stop_watching(self):
        if self._watched is not None:
            GLib.source_remove(self._watch_timer)
            self._watched = None
            self.lookup_action("watch-folder").set_state(GLib.Variant.new_boolean(False))

    def _watch_tick(self):
        if self._watched is None:
            return GLib.SOURCE_REMOVE
        if self._watch_new and self.editor is None:       # not under someone's hands: after the editor is closed
            self.toast("Added %d new photo%s" % (self._watch_new, "" if self._watch_new == 1 else "s"))
            self._watch_new = 0
            self.refresh(keep=True)
        if self._watch_look is None or self._watch_look.done():
            self._watch_look = self.engine.call("watch_folder", folder=self._watched)

            def done(f):
                try:
                    res = f.result()
                    got = 0 if res.is_error else len(res.json["imported"])
                except (EngineError, ValueError, KeyError):
                    return

                def count():
                    self._watch_new += got
                    return GLib.SOURCE_REMOVE
                if got:
                    GLib.idle_add(count)
            self._watch_look.add_done_callback(done)
        return GLib.SOURCE_CONTINUE

    def advance_after(self, photos, caps=False):
        """Auto advance (the menu's switch, or Caps Lock): after marking one photo, on to the next."""
        if not (caps or prefs.get("auto_advance")) or len(photos) != 1 or self.filter.unrated:
            return
        if self.editor is not None:
            self.open_neighbor(self.editor.photo, 1)
            return
        for i in range(self.store.get_n_items() - 1):
            if self.store.get_item(i) is photos[0]:
                self.selection.select_item(i + 1, True)
                self.grid.scroll_to(i + 1, Gtk.ListScrollFlags.FOCUS, None)
                return

    def _targets(self):
        if self.editor is not None:
            return [self.editor.photo]
        return self.picked_photos()

    def _after_edit(self, photos):
        """Edits were changed behind the editor's back: new thumbnails, and the open photo is read again."""
        for p in photos:
            self.photo_edited(p)
        if self.editor is not None and any(p.imgid == self.editor.photo.imgid for p in photos):
            self.open_editor(self.editor.photo)
        return GLib.SOURCE_REMOVE

    def transform(self, op):
        photos = self._targets()
        if not photos:
            self.toast("Select photos first")
            return
        if self.editor is not None:
            self.editor.save_now()
            self.editor._end_compare()       # the unedited picture was framed the old way
        fut = self.busy_for(self.engine.call("transform_images", imgids=[p.imgid for p in photos], op=op))

        def done(f):
            try:
                res = f.result()
                failed = None if res.is_error else res.json["failed"]
            except (EngineError, ValueError) as e:
                GLib.idle_add(self.toast, "Could not change the photo: %s" % e)
                return
            if res.is_error or failed:
                GLib.idle_add(self.toast, "Could not change the photo: %s" % (res.text if res.is_error else failed[0]["error"]))
            GLib.idle_add(self._after_edit, photos)

        fut.add_done_callback(done)

    def _copy_from(self, source, targets, what):
        """Put all the settings of `source` onto `targets`."""
        def read(f):
            try:
                stack = stack_from_history(f.result().json)
            except (EngineError, ValueError) as e:
                GLib.idle_add(self.toast, "Could not read the edits: %s" % e)
                return
            if not stack:
                GLib.idle_add(self.toast, "That photo has no edits to copy")
                return
            kept = self.keep_edits(targets)
            done = [self.engine.call("render", input={"imgid": p.imgid}, width=64, height=64, stack=stack) for p in targets]

            def finished(_f):
                bad = [d for d in done if d.exception() is not None or d.result().is_error]
                if bad:
                    GLib.idle_add(self.toast, "Could not apply the settings")
                else:
                    GLib.idle_add(self.toast_undo, "%s onto %d photo%s" % (what, len(targets), "" if len(targets) == 1 else "s"), kept)
                GLib.idle_add(self._after_edit, targets)

            done[-1].add_done_callback(finished)

        self.busy_for(self.engine.call("get_history", imgid=source.imgid)).add_done_callback(read)

    def apply_previous(self):
        previous = self.previous_photo
        targets = self._targets()
        if previous is None or not targets:
            self.toast("Open another photo first: Previous copies from the last one you edited")
            return
        if self.editor is not None:
            self.editor.save_now()
        self._copy_from(previous, [p for p in targets if p.imgid != previous.imgid] or targets,
                        "Applied the previous photo's settings")

    def sync_settings(self):
        """The open (or first selected) photo's settings onto the rest of the selection."""
        picked = self.picked_photos()
        source = self.editor.photo if self.editor is not None else (picked[0] if picked else None)
        targets = [p for p in picked if source is not None and p.imgid != source.imgid]
        if not targets:
            self.toast("Select the photos to sync to (Ctrl+click or Shift+click)")
            return
        if self.editor is not None:
            self.editor.save_now()
        self._copy_from(source, targets, "Synced the settings")

    def apply_preset(self):
        """One of the presets onto every selected photo."""
        photos = self._targets()
        if not photos:
            self.toast("Select photos first")
            return
        preset_list.choose(self, self.engine, len(photos), lambda preset: self._apply_preset_to(photos, preset))

    def _apply_preset_to(self, photos, preset):
        if self.editor is not None:
            self.editor.save_now()
        kept = self.keep_edits(photos)

        def done(f):
            try:
                res = f.result()
                failed = res.text if res.is_error else None
            except EngineError as e:
                failed = str(e)
            if failed:
                GLib.idle_add(self.toast, "Could not apply %s: %s" % (preset.title, failed))
            else:
                GLib.idle_add(self.toast_undo, "Applied %s to %d photo%s" % (preset.title, len(photos), "" if len(photos) == 1 else "s"), kept)
            GLib.idle_add(self._after_edit, photos)

        self.busy_for(self.engine.call("apply_style", name=preset.name, imgids=[p.imgid for p in photos])).add_done_callback(done)

    def match_exposure(self):
        """Make the selected photos as bright as the open (or first selected) one, going by how each was shot."""
        picked = self.picked_photos()
        source = self.editor.photo if self.editor is not None else (picked[0] if picked else None)
        targets = [p for p in picked if source is not None and p.imgid != source.imgid]
        if not targets:
            self.toast("Select the photos to match (Ctrl+click or Shift+click)")
            return
        if self.editor is not None:
            self.editor.save_now()

        kept = self.keep_edits(targets)

        def done(f):
            matched = False
            try:
                res = f.result()
                matched = not res.is_error and res.json["matched"] > 0
                said = res.text if res.is_error else (
                    "Matched the exposure of %d photo%s" % (res.json["matched"], "" if res.json["matched"] == 1 else "s")
                    + (", %d without shooting details left alone" % res.json["skipped"] if res.json["skipped"] else ""))
            except (EngineError, ValueError) as e:
                said = str(e)
            GLib.idle_add(*((self.toast_undo, said, kept) if matched else (self.toast, said)))
            GLib.idle_add(self._after_edit, targets)

        self.busy_for(self.engine.call("match_exposures", reference=source.imgid,
                                       imgids=[p.imgid for p in targets])).add_done_callback(done)

    def export_again(self):
        photos = self._targets()
        last = prefs.get("export") or {}
        if not photos:
            self.toast("Select photos first")
            return
        if not last.get("folder") or not last.get("format"):
            self.export(photos)
            return
        if self.editor is not None:
            self.editor.save_now()
        lossy = last["format"] in ("jpeg", "webp", "jxl")
        args = export_arguments([p.imgid for p in photos], last["folder"], last["format"],
                                last.get("quality", 92) if lossy else None, last.get("size", 0),
                                last.get("private", False), last.get("more"),
                                last.get("no_location", False))
        self.export_photos(args, last["folder"])

    def _ask(self, title, body, label, text, ok, apply):
        entry = Gtk.Entry(text=text, activates_default=True, width_chars=32)
        entry.update_property([Gtk.AccessibleProperty.LABEL], [label])
        dlg = Adw.AlertDialog(heading=title, body=body, extra_child=entry, default_response="ok", close_response="cancel")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("ok", ok)
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dlg.connect("response", lambda _d, r: r == "ok" and apply(entry.get_text().strip()))
        dlg.present(self)
        return dlg

    def _change_files(self, tool, photos, what, **args):
        """Rename or re-date: then the list is read again, names and order included."""
        if self.editor is not None:
            self.close_editor()         # it saves first, and holds the old name
        fut = self.busy_for(self.engine.call(tool, imgids=[p.imgid for p in photos], **args))

        def done(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self.toast, "Could not %s: %s" % (what, e))
                return
            if res.is_error:
                GLib.idle_add(self.toast, res.text)
            elif tool == "move_images" and res.json["failed"]:
                GLib.idle_add(self.toast, "%d could not be moved: a file of that name is already there, or it is missing"
                              % res.json["failed"])
            # a move changes the folders in the sidebar too
            again = self.refresh if tool == "move_images" else self.reload
            GLib.idle_add(lambda: again() or GLib.SOURCE_REMOVE)

        fut.add_done_callback(done)

    def edit_info(self):
        photos = self.picked_photos()
        if not photos:
            self.toast("Select photos first.")
            return
        info_dialog.open_info(self, photos)

    def edit_in_another_app(self):
        """A 16-bit copy of the photo as edited joins the library and opens in the image editor of your choice."""
        picked = self.picked_photos()
        photo = self.editor.photo if self.editor is not None else (picked[0] if picked else None)
        if photo is None:
            self.toast("Select a photo first")
            return
        if self.editor is not None:
            self.editor.save_now()

        def opened(launcher, res):
            try:
                launcher.launch_finish(res)
            except GLib.Error:
                pass            # the app chooser was closed: the copy stays in the library

        def made(imgid, path):
            if not getattr(self, "_edited_outside", None):
                self._edited_outside = set()
                self.connect("notify::is-active", self._back_from_outside)
            self._edited_outside.add(imgid)
            self.reload()
            Gtk.FileLauncher(file=Gio.File.new_for_path(path), always_ask=True).launch(self, None, opened)

        def done(f):
            try:
                res = f.result()
                if not res.is_error:
                    GLib.idle_add(lambda: made(res.json["imgid"], res.json["path"]) and False)
                    return
                said = res.text
            except (EngineError, ValueError) as e:
                said = str(e)
            GLib.idle_add(self.toast, said)

        self.busy_for(self.engine.call("edit_copy", imgid=photo.imgid)).add_done_callback(done)

    def _back_from_outside(self, *_a):
        """Back in the window: the other program may have saved, so the copies are drawn again."""
        if self.is_active():
            self._after_edit([p for i in range(self.store.get_n_items())
                              if (p := self.store.get_item(i)).imgid in self._edited_outside])

    def show_people(self):
        def show(tag):
            self._roll, self._tag, self._view = None, tag, None
            self.roll_list.unselect_all()
            self.reload()
        PeopleDialog(self.engine, show, self.refresh).present(self)

    def show_videos(self):
        VideosDialog(self.engine, self).present(self)

    def _layout_targets(self):
        """The selected photos, or everything in view when none is."""
        photos = self.picked_photos() or [self.store.get_item(i) for i in range(self.store.get_n_items())]
        if not photos:
            self.toast("No photos to use")
        return [p.imgid for p in photos]

    def print_layouts(self):
        if ids := self._layout_targets():
            PagesDialog(self, ids).present(self)

    def web_gallery(self):
        if ids := self._layout_targets():
            GalleryDialog(self, ids).present(self)

    def second_screen(self):
        def current():
            if self.editor is not None:
                return self.editor.photo.imgid
            picked = self.picked_photos()
            return picked[0].imgid if picked else None
        window = getattr(self, "_second", None)
        if window is None or not window.timer:
            self._second = SecondScreen(self.engine, current, self.get_application())
        self._second.present()

    def offline_copies(self, keep):
        """Whole copies of the selected photos on this computer, for when their drive or share is away."""
        ids = [p.imgid for p in self.picked_photos()]
        if not ids:
            self.toast("Select photos first")
            return
        self.toast("Copying to this computer\u2026" if keep else "Removing the kept copies\u2026")
        self.busy_begin()
        future = self.engine.call("offline_copies", imgids=ids, keep=keep)

        def done(f):
            def say():
                self.busy_end()
                try:
                    res = f.result()
                    if res.is_error:
                        raise ValueError(res.text)
                    done, failed = res.json["done"], res.json["failed"]
                    text = ("%d kept on this computer" if keep else "%d kept copies removed") % done
                    self.toast(text + (", %d could not be reached" % failed if failed else ""))
                except Exception as e:
                    self.toast("Could not do that: %s" % e)
            GLib.idle_add(say)
        future.add_done_callback(done)

    def make_virtual_copy(self):
        """Another version of each selected photo, with its own edits, starting from the same ones."""
        photos = self.picked_photos()
        if not photos:
            self.toast("Select photos first.")
            return

        def work():
            made = 0
            try:
                for p in photos:
                    made += not self.engine.call("duplicate_image", imgid=p.imgid, copy_edits=True).result(60).is_error
            except EngineError as e:
                GLib.idle_add(self.toast, str(e))
                return
            GLib.idle_add(done, made)

        def done(made):
            self.toast("Made %d virtual cop%s." % (made, "y" if made == 1 else "ies"))
            self.reload()
        threading.Thread(target=work, daemon=True).start()

    def ask_rename(self):
        photos = self._targets()
        if not photos:
            self.toast("Select photos first")
            return None
        return self._ask("Rename %d photo%s" % (len(photos), "" if len(photos) == 1 else "s"),
                         "The files themselves are renamed, with their sidecars. Use {name} {seq} {date} {year} {month} {day}; "
                         "the date is the capture date and the extension is kept.",
                         "New file name", "{date}_{seq}" if len(photos) > 1 else
                         os.path.splitext(os.path.basename(photos[0].path))[0], "Rename",
                         lambda pattern: self._change_files("rename_images", photos, "rename", pattern=pattern))

    def ask_move(self):
        """Move the files themselves into another folder; edits and ratings stay with them."""
        photos = self._targets()
        if not photos:
            self.toast("Select photos first")
            return
        dlg = Gtk.FileDialog(title="Move %d photo%s to" % (len(photos), "" if len(photos) == 1 else "s"),
                             initial_folder=folders.start(os.path.dirname(photos[0].path or "")))

        def chosen(d, r):
            try:
                folder = d.select_folder_finish(r).get_path()
            except GLib.Error:
                return
            self._change_files("move_images", photos, "move", folder=folder)
        dlg.select_folder(self, None, chosen)

    def ask_capture_time(self):
        photos = self._targets()
        if not photos:
            self.toast("Select photos first")
            return None

        def show(f):
            try:
                taken = f.result().json["exif"].get("datetime_taken", "")[:19]
            except (EngineError, ValueError, KeyError):
                taken = ""
            date = taken[:10].replace(":", "-") + taken[10:]
            GLib.idle_add(lambda: self._ask(
                "Change capture time",
                "The new time of %s%s." % (os.path.basename(photos[0].path),
                                           ("; the other photo moves by the same amount" if len(photos) == 2 else
                                            "; the other %d photos move by the same amount" % (len(photos) - 1)) if len(photos) > 1 else ""),
                "Date and time", date or "2025-01-01 12:00:00", "Change",
                lambda to: self._change_files("set_capture_time", photos, "change the time", to=to)) and False)

        self.engine.call("get_metadata", imgid=photos[0].imgid).add_done_callback(show)
        return None

    def lights_out(self):
        """Nothing but the photo on black; L or Escape comes back, the arrows go on to the neighbors."""
        photo = self.editor.photo if self.editor is not None else (self.picked_photos() or [None])[0]
        if photo is None:
            self.toast("Select a photo first")
            return
        LightsOut(self, photo).present()


class LightsOut(Gtk.Window):
    def __init__(self, window, photo):
        super().__init__(transient_for=window, modal=True, title="Lights out", decorated=False)
        self.window, self.photo = window, photo
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True, hexpand=True, vexpand=True)
        self.picture.update_property([Gtk.AccessibleProperty.LABEL], ["The photo on black"])
        css = Gtk.CssProvider()
        css.load_from_string("window.lights-out { background: black; }")
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.add_css_class("lights-out")
        self.set_child(self.picture)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_a: self.close())
        self.add_controller(click)
        self.fullscreen()
        self._load()

    def _load(self):
        photo = self.photo
        if photo.texture is not None:
            self.picture.set_paintable(photo.texture)

        def done(f):
            try:
                data = f.result().image_bytes
            except EngineError:
                return
            if data:
                GLib.idle_add(self._show, photo, data)

        self.window.engine.call("preview", imgid=photo.imgid, size=2048, format="jpeg", **screen_color.args()).add_done_callback(done)

    def _show(self, photo, data):
        if photo is self.photo:
            self.picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        return GLib.SOURCE_REMOVE

    def _key(self, _ctl, keyval, _code, _state):
        if keyval in (Gdk.KEY_Escape, Gdk.KEY_l, Gdk.KEY_L):
            self.close()
            return True
        step = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1}.get(keyval)
        if step is None:
            return False
        store = self.window.store
        for i in range(store.get_n_items()):
            if store.get_item(i).imgid == self.photo.imgid and 0 <= i + step < store.get_n_items():
                self.photo = store.get_item(i + step)
                self._load()
                break
        return True

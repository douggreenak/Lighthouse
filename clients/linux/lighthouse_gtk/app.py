"""Lighthouse for GNOME: library window."""
import collections
import concurrent.futures
import os
import sys
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from . import __version__  # noqa: E402
from . import stacks  # noqa: E402
from . import albums
from .app_text import describe_photo, rating_text  # noqa: E402
from . import export_run  # noqa: E402
from .culling import action_for, plan, state_of, undo_calls  # noqa: E402
from . import cards, filters, render_cache  # noqa: E402
from .filters import COLORS, SORTS, LibraryFilter  # noqa: E402
from .editor import EditorPage  # noqa: E402
from . import companion, diag, relink
from .merge_dialog import MergeDialog
from .engine import Engine, EngineError  # noqa: E402
from .export import ExportDialog  # noqa: E402
from .survey import SurveyPage  # noqa: E402
from .settings import describe, only_sections, section_ops, stack_from_history  # noqa: E402
from .develop import SECTIONS, TRACKS, stack_for, track_class  # noqa: E402
from .lightroom import parse_preset, preset_stack, to_values  # noqa: E402
from . import denoise, folders, more  # noqa: E402
from . import prefs, projects, tool_strip, updater  # noqa: E402
from .welcome import WelcomeWindow  # noqa: E402
from .restore import RestoreError, check_backup, restore  # noqa: E402
from .lr_import import (TABLE as LR_TABLE, apply as apply_lightroom, apply_collections, curve_stack as lr_curve_stack,  # noqa: E402
                        collections_from_catalog, from_catalog, from_folder)

APP_ID = "io.github.douggreenak.Lighthouse"
THUMB = 256

TIGHT_TILE = 110       # thumbnails smaller than this get smaller stars, or a label beside them cuts the stars off
THUMB_BAR = 24         # the height of the stars bar over the bottom of a thumbnail
LABEL_CSS = {"red": "#e01b24", "yellow": "#f5c211", "green": "#33d17a",
             "blue": "#3584e4", "purple": "#9141ac"}

CSS = """
.mask-add { padding-left: 4px; padding-right: 4px; }
gridview.photo-grid > child { padding: 0; margin: 0 2px; border-radius: 12px; }
.thumb { border-radius: 8px; background: alpha(@window_fg_color, 0.06); }
.thumb-info { background: alpha(black, 0.62); color: white; padding: 4px 6px;
              border-radius: 0 0 8px 8px; }
.stars { letter-spacing: 1px; font-size: 0.85em; }
.tight .stars { letter-spacing: 0; font-size: 0.68em; }
/* neutral and in between: a white or colored surround changes how the photo itself looks */
.viewer-surface { background: #3c3c3c; }
.mini { min-width: 22px; min-height: 22px; padding: 0; }
.slim { padding-top: 3px; padding-bottom: 3px; }
.slim marks { margin-top: 0; margin-bottom: 0; }
.slim mark indicator { min-height: 4px; }
.side-row { min-height: 0; }
.side-row > box.header { min-height: 36px; }
.slideshow { background: black; }
.stack-badge { min-height: 0; min-width: 0; padding: 2px 7px; border-radius: 999px; font-size: 0.8em; }
.loading-badge { color: white; background: rgba(0,0,0,0.6); border-radius: 999px; padding: 5px 14px 5px 10px; }
.slideshow-caption { color: rgba(255,255,255,0.8); background: rgba(0,0,0,0.45); border-radius: 6px; padding: 4px 10px; }
.survey-current { outline: 3px solid @accent_bg_color; outline-offset: -3px; }
.local-selected { outline: 2px solid @accent_bg_color; border-radius: 8px; }
.label-dot { min-width: 9px; min-height: 9px; border-radius: 5px; }
""" + tool_strip.CSS + "".join(".label-%s { background: %s; }\n" % (n, c) for n, c in LABEL_CSS.items()) + "".join(
    # a slider about color shows the colors; the fill would hide them
    "scale.%s > trough { background: linear-gradient(to right, %s); min-height: 5px; }\nscale.%s > trough > highlight { background: none; }\n"
    % (track_class(key), ", ".join(colors), track_class(key)) for key, colors in TRACKS.items())


def import_words(res):
    """What an import did, in a sentence."""
    new, have, bad = (int(res.get(k) or 0) for k in ("imported", "already", "failed"))
    parts = []
    if new:
        parts.append("%d photo%s imported" % (new, "" if new == 1 else "s"))
    if have:
        parts.append("%d already here" % have if new or bad else "These photos are already here" if have > 1 else "This photo is already here")
    if bad:
        parts.append("%d could not be read" % bad)
    return ", ".join(parts) or "No photos found there"


SHORTCUTS = [
    ("Rating and culling", [("0 to 5", "Set the stars"), ("X", "Reject"), ("P", "Flag as a pick"),
                            ("6  7  8  9", "Red, yellow, green, blue label"), ("Ctrl+Z", "Undo the last change to the marks or to several photos")]),
    ("Library", [("Ctrl+A", "Select all"), ("Ctrl+Shift+A", "Select none"), ("Ctrl+Shift+I", "Import photos"), ("Ctrl+I", "Invert the selection"), ("Delete", "Remove the selected photos, or move them to the trash"), ("Ctrl+[ / Ctrl+]", "Rotate left / right"),
                 ("L", "Lights out"), ("Ctrl+E", "Export"), ("Ctrl+Shift+E", "Export again with the last settings"), ("Ctrl+Shift+S", "Sync settings to the selection"), ("B", "Add to the Quick Collection"),
                 ("N", "Compare the selected photos side by side"), ("Ctrl+Shift+C / V", "Copy / paste settings"),
                 ("Tab", "Hide or show the sidebar"), ("F11", "Full screen"), ("F1 or Ctrl+?", "This list")]),
    ("Editor", [("Esc", "Back to the library"), ("Arrow keys", "Previous / next photo, even with a slider selected"), ("Mouse wheel", "Zoom in and out"), ("Ctrl+Z / Ctrl+Shift+Z", "Undo / redo"),
                ("Z", "Fit or 100%"), ("C or R", "Crop"), ("X while cropping", "Turn the crop"), ("O while cropping", "Change the guides"), ("Ctrl+Alt+V", "Previous photo's settings"),
                ("Home / End", "First / last photo"), ("W", "White balance eyedropper"), ("J", "Show clipping"), ("\\", "Before"), ("Y", "Compare before and after"),
                ("I", "Photo information"), ("Tab or F8", "Hide or show the edit panel"), ("Ctrl+U", "Auto tone")]),
]


def stack_menu():
    menu = Gio.Menu()
    menu.append("Stack the selected photos", "win.stack-stack")
    menu.append("Unstack", "win.stack-unstack")
    menu.append("Stack bursts (shots 2 seconds apart)", "win.stack-bursts")
    return menu


class Photo(GObject.Object):
    # imgid and path are plain attributes: they never change on an object, and a property costs as much to set as
    # everything else here together, which a big library pays thousands of times over
    rating = GObject.Property(type=int)
    labels = GObject.Property(type=object)
    rejected = GObject.Property(type=bool, default=False)
    flagged = GObject.Property(type=bool, default=False)
    texture = GObject.Property(type=object)
    stack_count = GObject.Property(type=int)     # above 0: stands for, or heads, a stack of this many
    failed = GObject.Property(type=bool, default=False)   # the engine could not make a thumbnail: stop showing the spinner

    def __init__(self, imgid, path, rating, labels, rejected=False, flagged=False):
        super().__init__()
        self.imgid, self.path, self.rating, self.labels = imgid, path, rating, labels
        self.rejected = rejected
        self.flagged = flagged
        self.version = 0      # above 0 for a virtual copy
        self.stack = 0        # the top photo of the stack it is in, 0 for none
        self.texture = None
        self.taken = 0        # when it was taken (only for ordering), 0 when the file does not say
        self.place = 0        # where it comes in the grid's order
        self.wanted = False   # a visible cell is waiting for this thumbnail
        self.queued = False


class ThumbLoader:
    """Fetches thumbnails a few at a time, most recently shown first.

    The engine makes up to four at once, so four requests are kept outstanding; asking for one per cell as a grid
    scrolls would make it render pictures already scrolled past. Here a cell that is no longer visible is simply
    skipped, and at most four pictures are in flight to be wasted.
    """

    WORKERS = 4

    def __init__(self, engine):
        self.engine = engine
        self._stack = []
        self.in_order = False      # the filmstrip loads left to right, from the photo being edited; a grid, the newest first
        self._cv = threading.Condition()
        self._stop = False
        for _ in range(self.WORKERS):
            threading.Thread(target=self._run, daemon=True).start()

    def want(self, photo):
        photo.wanted = True
        if (photo.texture is not None and not getattr(photo, "stale", False)) or photo.queued:
            return
        photo.queued = True
        with self._cv:
            self._stack.append(photo)
            self._cv.notify()

    def unwant(self, photo):
        photo.wanted = False

    def pending(self):
        """True while a picture someone is looking at is still to be fetched."""
        with self._cv:
            return bool(self._stack)

    def stop(self):
        with self._cv:
            self._stop = True
            self._cv.notify_all()

    def _run(self):
        while True:
            with self._cv:
                while not self._stack and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                photo = self._stack.pop(0 if self.in_order else -1)
            photo.queued = False
            if not photo.wanted:
                continue
            try:
                res = self.engine.call("thumbnail", imgid=photo.imgid, size=THUMB).result(120)
            except EngineError:
                GLib.idle_add(self._set_failed, photo)
                continue
            data = res.image_bytes
            if not data:
                GLib.idle_add(self._set_failed, photo)
                continue
            # the picture is decoded here, on the worker: a texture can be made on any thread, and decoding a
            # screenful of them on the main thread was what a scroll stuttered on
            try:
                texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            except GLib.Error:
                GLib.idle_add(self._set_failed, photo)
                continue
            GLib.idle_add(self._set_texture, photo, texture)

    @staticmethod
    def _set_texture(photo, texture):
        photo.texture = texture
        photo.stale = False
        return GLib.SOURCE_REMOVE

    @staticmethod
    def _set_failed(photo):
        photo.failed = True
        return GLib.SOURCE_REMOVE


class ThumbBuilder:
    """Makes the thumbnail of every photo in the library ahead of time, one at a time and only while nothing else is
    wanted, so that scrolling anywhere finds them ready. An edit puts its photo back at the head of the line."""

    def __init__(self, engine, busy):
        self.engine = engine
        self.busy = busy          # true while the person is waiting for something or working
        self._todo = collections.OrderedDict()
        self._done = set()
        self._cv = threading.Condition()
        self._stop = False
        self.working = False
        threading.Thread(target=self._run, daemon=True).start()

    def add(self, imgids):
        with self._cv:
            for i in imgids:
                if i not in self._done:
                    self._todo[i] = None
            self._cv.notify()

    def redo(self, imgid):
        with self._cv:
            self._done.discard(imgid)
            self._todo[imgid] = None
            self._todo.move_to_end(imgid, last=False)
            self._cv.notify()

    def left(self):
        with self._cv:
            return len(self._todo) + (1 if self.working else 0)

    def stop(self):
        with self._cv:
            self._stop = True
            self._cv.notify_all()

    def _run(self):
        while True:
            with self._cv:
                while not self._todo and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
            if self.busy():
                time.sleep(0.3)
                continue
            with self._cv:
                if not self._todo:
                    continue
                imgid = self._todo.popitem(last=False)[0]
                self.working = True
                self._done.add(imgid)         # one that cannot be made is not tried over and over
            try:
                self.engine.call("thumbnail", imgid=imgid, size=THUMB, build=True).result(300)
            except (EngineError, TimeoutError, concurrent.futures.TimeoutError):
                with self._cv:
                    self._done.discard(imgid)     # the engine stopped: the next listing asks again
                time.sleep(1.0)
            finally:
                self.working = False


_DEATHS = []          # when the engine stopped on its own, this run (see LibraryWindow._try_auto_restart)


class KeptEdits(list):
    """A step for Ctrl+Z in the grid: (photo, what reset_history takes to put its edits back) for each photo changed."""


def edited_since(then, now):
    """The photos whose history mark is not what it was. Both are futures of history_marks; one that failed says nothing."""
    try:
        before = {m["imgid"]: m["mark"] for m in then.result().json}
        return {m["imgid"] for m in now.result().json if before.get(m["imgid"], m["mark"]) != m["mark"]}
    except (EngineError, ValueError, TypeError, KeyError):
        return set()


class LibraryWindow(more.MoreActions, denoise.DenoiseActions, Adw.ApplicationWindow):
    def __init__(self, app, engine, project=None):
        win = prefs.get("window") or {}
        super().__init__(application=app, title=project.name if project else "Lighthouse",
                         default_width=max(640, int(win.get("w", 1280))), default_height=max(480, int(win.get("h", 800))))
        if win.get("max"):
            self.maximize()
        self._bound = set()           # the grid cells holding a photo now
        self._cull_undo = []          # what the last rating, flag and label changes replaced, newest last
        self.engine = engine
        self.project = project
        self._external_timer = 0
        engine.on_change = self._engine_changed
        engine.on_live = lambda params: GLib.idle_add(self._tablet, params)
        engine.on_died = lambda: GLib.idle_add(self._engine_died)
        self._engine_gone = False
        try:
            from .cards import CardWatcher
            self._cards = CardWatcher(self.card_inserted)
        except Exception:       # no GIO volume monitor (a bare session): cards are simply not noticed
            self._cards = None
        self.loader = ThumbLoader(engine)
        self._seen_thumbs = collections.OrderedDict()     # imgid -> texture, the most recent last
        self._last_activity = 0.0
        self.builder = ThumbBuilder(engine, lambda: self.loader.pending() or time.monotonic() - self._last_activity < 2.0)
        self.rolls = []
        self.filter = LibraryFilter()
        self._roll = None             # film roll shown, None for all
        self.store = Gio.ListStore.new(Photo)

        split = Adw.NavigationSplitView()
        split.set_sidebar(self._build_sidebar())
        split.set_content(self._build_content())
        self.nav = Adw.NavigationView()
        self.nav.add(Adw.NavigationPage(title="Lighthouse", child=split))
        # shown over every page while a folder of photos cannot be reached or found
        self.folder_banner = Adw.Banner(button_label="Locate…")
        self.folder_banner.connect("button-clicked", lambda _b: self.show_relink())
        under = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        under.append(self.folder_banner)
        self.nav.set_vexpand(True)
        under.append(self.nav)
        self.toasts = Adw.ToastOverlay(child=under)
        self.crash_layer = Gtk.Overlay(child=self.toasts)       # the full-window error for a stopped engine goes here
        self.set_content(self.crash_layer)
        self.connect("close-request", self._on_close)
        wkeys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wkeys.connect("key-pressed", self._on_window_key)
        self.add_controller(wkeys)
        self.split = split
        self._sidebar_hidden = False       # by Tab
        self._room = "wide"
        # a sidebar beside a photo and an edit panel leaves the photo too little in a small window
        for condition, room in (("max-width: 1360px", "editor"), ("max-width: 960px", "narrow")):
            point = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(condition))
            point.connect("apply", lambda _b, room=room: self._fit_sidebar(room))
            point.connect("unapply", lambda _b: self._fit_sidebar("wide"))
            self.add_breakpoint(point)
        self.set_size_request(800, 520)
        self.refresh()
        if not os.environ.get("LIGHTHOUSE_NO_UPDATE_CHECK"):
            GLib.timeout_add_seconds(2, lambda: self._update_result() or GLib.SOURCE_REMOVE)
            GLib.timeout_add_seconds(5, lambda: self.check_updates(silent=True) or GLib.SOURCE_REMOVE)
            # a window left open for days still hears about a new release
            GLib.timeout_add_seconds(4 * 3600, lambda: self.check_updates(silent=True) or GLib.SOURCE_CONTINUE)

    # -- layout ---------------------------------------------------------
    def _fit_sidebar(self, room=None):
        """The sidebar steps aside while editing in a smaller window, and in a narrow one always."""
        if room is not None:
            self._room = room
            small = room != "wide"                   # what goes is in the Photo menu too
            self.qr_btn.set_visible(room != "narrow")
            self.update_btn.set_visible(not small or self.update_btn.has_css_class("suggested-action"))
            self.count_label.set_visible(not small)
            self.search_entry.set_width_chars(8 if small else 16)
            self.size_scale.set_size_request(80 if small else 110, -1)
        away = self._sidebar_hidden or self._room == "narrow" or self._room == "editor" and self.editor is not None
        if away != self.split.get_collapsed():
            if away:
                self.split.set_show_content(True)
            self.split.set_collapsed(away)

    def _build_sidebar(self):
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title=self.project.name if self.project else "Lighthouse", subtitle=""))
        home = Gtk.Button(icon_name="go-home-symbolic", tooltip_text="Back to your projects")
        home.update_property([Gtk.AccessibleProperty.LABEL], ["Back to your projects"])
        home.connect("clicked", lambda _b: self.close_project())
        header.pack_start(home)
        self.roll_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.roll_list.add_css_class("navigation-sidebar")
        self.roll_list.connect("row-selected", self._on_roll_selected)
        scroll = Gtk.ScrolledWindow(vexpand=True, child=self.roll_list)
        view = Adw.ToolbarView(content=scroll)
        view.add_top_bar(header)
        return Adw.NavigationPage(title="Library", child=view)

    def _build_content(self):
        header = Adw.HeaderBar()
        self.content_header = header
        ways = Gio.Menu()
        ways.append("Import with copy, rename and preset…", "win.ingest")
        ways.append("Watch a folder for new photos", "win.watch-folder")
        edits = Gio.Menu()
        edits.append("Lightroom edits from a catalog…", "win.lr-catalog")
        edits.append("Lightroom edits from sidecars…", "win.lr-folder")
        ways.append_section(None, edits)
        import_btn = Adw.SplitButton(label="Import", tooltip_text="Add photos to the project (Ctrl+Shift+I)",
                                     dropdown_tooltip="More ways to import", menu_model=ways)
        self.import_btn = import_btn
        import_btn.add_css_class("suggested-action")
        import_btn.connect("clicked", self._on_import)
        header.pack_start(import_btn)
        search = Gtk.SearchEntry(placeholder_text="Search file names", width_chars=16)
        search.connect("search-changed", lambda e: self._set_filter(text=e.get_text()))
        search.update_property([Gtk.AccessibleProperty.LABEL], ["Search file names"])
        self.search_entry = search
        header.pack_start(search)
        export_btn = Gtk.Button(label="Export…", tooltip_text="Export the selected photos (or all)")
        export_btn.connect("clicked", self._on_export)
        header.pack_start(export_btn)
        self.qr_btn = companion.qr_button(self)
        header.pack_start(self.qr_btn)

        def group(*items):
            menu = Gio.Menu()
            for label, action in items:
                menu.append(label, "win." + action)
            return menu

        for name, action in (("mark", action_for), ("label-photos", lambda color: ("label", color))):
            act = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
            act.connect("activate", lambda _a, v, action=action: self.cull(self.picked_photos(), action(v.get_string())))
            self.add_action(act)
        only = Gio.Menu()
        for sec in SECTIONS:
            only.append(sec.title, "win.paste-%s" % sec.id)
            act = Gio.SimpleAction.new("paste-%s" % sec.id, None)
            act.connect("activate", lambda *_a, sec=sec: self.paste_settings(section_ops(sec)))
            self.add_action(act)
        settings = group(("Copy settings", "copy-settings"), ("Paste settings", "paste-settings"))
        settings.append_submenu("Paste only…", only)
        for label, action in (("Apply previous settings (Ctrl+Alt+V)", "previous-settings"),
                              ("Sync settings to the selection (Ctrl+Shift+S)", "sync-settings"),
                              ("Match exposure across the selection", "match-exposure"),
                              ("Auto sync the selected photos", "auto-sync"),
                              ("Apply a preset…", "apply-preset"),
                              ("Apply a Lightroom preset…", "lr-preset"), ("Reset edits", "reset-edits")):
            settings.append(label, "win." + action)
        marking = group(("Compare side by side", "survey"), ("Title, caption and keywords… (Ctrl+K)", "info"),
                        ("Make virtual copy (Ctrl+')", "virtual-copy"), ("AI Denoise\u2026", "ai-denoise"), ("Super Resolution\u2026", "ai-enlarge"),
                        ("Edit in another app…", "edit-external"),
                        ("Add to collection\u2026", "add-to-collection"), ("Auto advance after marking", "auto-advance"))
        changing = Gio.Menu()
        changing.append_submenu("Edit settings", settings)
        changing.append_submenu("Rotate and flip", more.transform_menu())
        changing.append_submenu("Stacks", stack_menu())
        changing.append_submenu("Merge", group(("Merge selected to HDR", "merge-hdr"),
                                               ("Stitch selected into a panorama", "merge-pano"),
                                               ("Merge settings\u2026", "merge-settings")))
        changing.append_submenu("Files", group(("Rename files…", "rename-photos"), ("Move to another folder…", "move-photos"),
                                               ("Keep on this computer", "keep-here"),
                                               ("Remove the kept copy", "drop-copy"),
                                               ("Change capture time…", "capture-time"),
                                               ("Write XMP files for selected photos", "write-xmp"),
                                               ("Copy originals with edits…", "copy-with-edits"),
                                               ("Remove or move to trash\u2026", "remove-photos")))
        showing = group(("Export again (Ctrl+Shift+E)", "export-again"), ("Print…", "print"),
                        ("Print layouts…", "print-layouts"), ("Web gallery…", "web-gallery"))
        showing.append_submenu("View", group(("Slideshow (selected, or all in view)", "slideshow"),
                                             ("Shuffled slideshow", "slideshow-shuffle"), ("Map…", "map"),
                                             ("Add locations from a GPS track…", "gpx"), ("People…", "people"), ("Videos…", "videos"), ("Second screen", "second-screen"), ("Lights out (L)", "lights-out")))
        rest = Gio.Menu()
        rest.append_submenu("Library", group(("Photos not found\u2026", "relink"),
                                             ("Check library for missing photos…", "check-library"),
                                             ("Restore library from a backup…", "restore-library"),
                                             ("Close project…", "close-project")))
        for label, action in (("iPad and tablet companion…", "companion"), ("Keyboard shortcuts", "shortcuts"),
                              ("Check for updates…", "check-updates")):
            rest.append(label, "win." + action)
        photo_menu = Gio.Menu()
        for part in (marking, changing, showing, rest):
            photo_menu.append_section(None, part)
        header.pack_start(Gtk.MenuButton(label="Photo", menu_model=photo_menu,
                                         tooltip_text="Everything to do with the selected photos"))
        for name, handler in (("close-project", lambda *_a: self.close_project()),
                              ("open-selected", lambda *_a: (self.picked_photos() or [None])[0] and self.open_editor(self.picked_photos()[0])),
                              ("export-selected", lambda *_a: self._on_export(None)),
                              ("show-in-folder", lambda *_a: self.show_in_folder()),
                              ("copy-path", lambda *_a: self.copy_path()),
                              ("shortcuts", lambda *_a: self.show_shortcuts()),
                              ("companion", lambda *_a: companion.show(self)),
                              ("ingest", self._ingest), ("lr-catalog", self._lr_catalog), ("lr-folder", self._lr_folder),
                              ("lr-preset", lambda *_a: self.lr_preset()),
                              ("survey", lambda *_a: self.survey()),
                              ("merge-hdr", lambda *_a: self.merge_selected("hdr")),
                              ("merge-pano", lambda *_a: self.merge_selected("panorama")),
                              ("merge-settings", lambda *_a: self.merge_settings_action()),
                              ("relink", lambda *_a: self.show_relink()),
                              ("write-xmp", lambda *_a: self.write_xmp_selected()),
                              ("copy-with-edits", lambda *_a: self.copy_with_edits()),
                              ("print", lambda *_a: self.print_selected()),
                              ("map", lambda *_a: self.show_map()), ("gpx", lambda *_a: self.ask_gpx()),
                              ("slideshow", lambda *_a: self.slideshow()),
                              ("slideshow-shuffle", lambda *_a: self.slideshow(True)),
                              ("copy-settings", lambda *_a: self.copy_settings()),
                              ("paste-settings", lambda *_a: self.paste_settings()),
                              ("reset-edits", lambda *_a: self.reset_edits()),
                              ("remove-photos", lambda *_a: self.remove_selected()),
                              ("add-to-collection", lambda *_a: self.ask_collection()),
                              ("quick-collection", lambda *_a: self.add_to_collection(albums.QUICK)),
                              ("remove-from-collection", lambda *_a: self.remove_from_collection()),
                              ("restore-library", lambda *_a: self.restore_library()),
                              ("check-updates", lambda *_a: self.check_updates()),
                              ("check-library", lambda *_a: self.check_library())):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", handler)
            self.add_action(act)
        self._open_stacks = set()
        for how in ("stack", "unstack", "bursts"):
            act = Gio.SimpleAction.new("stack-" + how, None)
            act.connect("activate", lambda *_a, how=how: self.stack_action(how))
            self.add_action(act)
        self.setup_more_actions()
        self.sync_group = []
        sync = Gio.SimpleAction.new_stateful("auto-sync", None, GLib.Variant.new_boolean(False))
        sync.connect("activate", lambda act, _p: self.toggle_auto_sync(act))
        self.add_action(sync)
        self.count_label = Gtk.Label(css_classes=["dim-label"])
        header.pack_end(self.count_label)
        header.set_title_widget(Gtk.Box())      # the page title ("Photos") only got squeezed to "Pho…" between the buttons
        self.busy_spinner = Adw.Spinner(visible=False, width_request=16, height_request=16)
        header.pack_end(self.busy_spinner)
        # icon names differ between themes (GNOME's newer one has funnel-symbolic); a
        # missing one draws a placeholder, so take the first the theme has, or say it in words
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        icon = next((n for n in ("funnel-symbolic", "view-filter-symbolic", "filter-symbolic")
                     if theme.has_icon(n)), None)
        self.filter_btn = Gtk.MenuButton(tooltip_text="Filter and sort",
                                         popover=self._build_filter_popover())
        if icon:
            self.filter_btn.set_icon_name(icon)
        else:
            self.filter_btn.set_label("Filter")
        self.filter_btn.update_property([Gtk.AccessibleProperty.LABEL], ["Filter and sort"])
        header.pack_end(self.filter_btn)
        # always there: a click checks GitHub and offers the update; once one is known the button says so
        uicon = next((n for n in ("software-update-available-symbolic", "emblem-synchronizing-symbolic", "view-refresh-symbolic")
                      if theme.has_icon(n)), None)
        self.update_btn = Gtk.Button(tooltip_text="Check for updates")
        if uicon:
            self.update_btn.set_icon_name(uicon)
        else:
            self.update_btn.set_label("Updates")
        self.update_btn.update_property([Gtk.AccessibleProperty.LABEL], ["Check for updates"])
        self.update_btn.connect("clicked", lambda _b: self.check_updates())
        header.pack_end(self.update_btn)
        self.tile_px = THUMB // 2 + 24
        self.tile_h = round(self.tile_px * 2 / 3) + THUMB_BAR
        self.size_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 90, 320, 10)
        self.size_scale.set_value(self.tile_px)
        self.size_scale.set_draw_value(False)
        self.size_scale.set_size_request(110, -1)
        self.size_scale.set_tooltip_text("Thumbnail size")
        self.size_scale.update_property([Gtk.AccessibleProperty.LABEL], ["Thumbnail size"])
        self.size_scale.connect("value-changed", lambda sc: self.set_tile_size(int(sc.get_value())))
        header.pack_end(self.size_scale)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._cell_setup)
        factory.connect("bind", self._cell_bind)
        factory.connect("unbind", self._cell_unbind)
        self.selection = Gtk.MultiSelection(model=self.store)
        self.grid = Gtk.GridView(model=self.selection, factory=factory, max_columns=12,
                                 min_columns=2)
        self.grid.add_css_class("navigation-sidebar")
        self.grid.add_css_class("photo-grid")
        self.grid.set_single_click_activate(False)
        self.grid.connect("activate", self._on_activate_photo)
        # capture phase: the grid itself answers Home and End first (the ends of a row) and keeps the key
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_grid_key)
        self.grid.add_controller(keys)
        scroll = self.scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True, child=self.grid)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_drop)
        scroll.add_controller(drop)
        for adj in (scroll.get_vadjustment(), scroll.get_hadjustment()):
            adj.connect("value-changed", lambda *_a: self._schedule_visible())
        self._grid_size = None
        self._settle_frames = 0
        for adj in (scroll.get_vadjustment(), scroll.get_hadjustment()):
            adj.connect("changed", lambda *_a: self._grid_resized())
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._on_strip_wheel)
        scroll.add_controller(wheel)
        click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        click.connect("pressed", self._on_right_click)
        self.grid.add_controller(click)
        # the wheel's middle button flags the photo under the pointer
        # in the capture phase: the photo cells and the scrolled window also answer a press, and one that claims it first
        # left the flag to work only now and then
        middle = Gtk.GestureClick(button=Gdk.BUTTON_MIDDLE, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        middle.connect("pressed", self._on_middle_click)
        self.grid.add_controller(middle)
        # in the editor's filmstrip a plain click opens a photo; Ctrl+click and Shift+click pick several for HDR or Pano (the grid's own selection)
        pick = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pick.connect("released", self._on_strip_click)
        scroll.add_controller(pick)

        self.empty = Adw.StatusPage(
            icon_name="folder-pictures-symbolic", title="No photos yet",
            description="Import a folder of photos, or drop them here.")
        self.empty_btn = Gtk.Button(label="Import photos\u2026", halign=Gtk.Align.CENTER, css_classes=["suggested-action", "pill"])
        self.empty_btn.connect("clicked", self._on_import)
        self.empty.set_child(self.empty_btn)
        self.stack = Gtk.Stack(vhomogeneous=False)     # else the strip is as tall as the tallest page, the empty-library message
        self.stack.add_named(scroll, "grid")
        self.stack.add_named(self.empty, "empty")
        # shown until the first list arrives, so an empty-looking library is never mistaken for an empty one
        self.stack.add_named(Adw.StatusPage(child=Adw.Spinner(halign=Gtk.Align.CENTER, width_request=48, height_request=48),
                                            title="Loading your photos", hexpand=True, vexpand=True,
                                            halign=Gtk.Align.FILL, valign=Gtk.Align.FILL), "loading")
        self.stack.set_visible_child_name("loading")

        # one view: the open photo sits above the grid, which shrinks to a strip beside it
        self.editor = None
        self.editor_slot = Adw.Bin(vexpand=True, visible=False)
        self.stack.set_vexpand(True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(self.editor_slot)
        # a bar above the strip to drag up or down: the thumbnails grow and shrink with it
        self.strip_grip = Gtk.Box(height_request=10, visible=False, css_classes=["strip-grip"],
                                  tooltip_text="Drag to resize the filmstrip")
        self.strip_grip.set_cursor_from_name("ns-resize")
        self.strip_grip.append(Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER))
        grip = Gtk.GestureDrag()
        grip.connect("drag-begin", lambda *_a: setattr(self, "_grip_from", self.strip_px))
        grip.connect("drag-update", lambda _g, _dx, dy: self._resize_strip(self._grip_from - dy))
        grip.connect("drag-end", lambda *_a: self._save_strip_px())
        self.strip_grip.add_controller(grip)
        body.append(self.strip_grip)
        body.append(self.stack)
        self._exports = []          # the ExportRuns on their way
        self._bulk = 0              # pastes and resets on their way
        self._closing_anyway = self._close_when_done = self._then_welcome = False
        self._asking = None
        body.append(self._export_bar())
        body.append(self.denoise_bar())
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(header)
        return Adw.NavigationPage(title="Photos", child=view)

    # -- grid cells -----------------------------------------------------
    def set_tile_size(self, px):
        """Make the thumbnails px wide, in the cells already on screen and in those made later."""
        self.tile_px = px
        self.tile_h = self._tile_height(px)
        self._apply_tile_size()
        self._grid_resized()

    def _tile_height(self, width):
        """Most photos are 3:2 and fill a tile of that shape. The strip's tiles are as high as the strip."""
        return width if self.scroll.get_policy()[1] == Gtk.PolicyType.NEVER else round(width * 2 / 3) + THUMB_BAR

    def _grid_resized(self):
        """A bigger window or a new strip height shows cells that were out of view, and new columns have another width.
        Looked at for a few frames, until the layout is done: a callback that stays would keep the window drawing."""
        def frame(scroll, _clock):
            self._settle_frames -= 1
            self._shape_tiles()
            now = scroll.get_width(), scroll.get_height()
            if now != self._grid_size:
                self._grid_size = now
                self._schedule_visible()
            return self._settle_frames > 0
        running, self._settle_frames = self._settle_frames > 0, 4
        if not running:
            self.scroll.add_tick_callback(frame)

    def _shape_tiles(self):
        """The columns come out wider than asked for, to fill the window: the height follows."""
        cell = self.grid.get_first_child()
        overlay = cell.get_first_child() if cell is not None else None
        if not isinstance(overlay, Gtk.Overlay) or overlay.get_width() <= 0:
            return
        h = self._tile_height(max(overlay.get_width(), self.tile_px))
        if h != self.tile_h and self.scroll.get_policy()[1] != Gtk.PolicyType.NEVER:
            self.tile_h = h
            self._apply_tile_size()

    def _apply_tile_size(self):
        px, high = self.tile_px, self.tile_h
        cell = self.grid.get_first_child()
        while cell is not None:
            overlay = cell.get_first_child()
            if isinstance(overlay, Gtk.Overlay):
                overlay.set_size_request(px, high)
                (overlay.add_css_class if px < TIGHT_TILE else overlay.remove_css_class)("tight")
                if overlay.get_child() is not None:
                    overlay.get_child().set_size_request(px, high - THUMB_BAR)
            cell = cell.get_next_sibling()
        self.grid.queue_resize()

    def _cell_setup(self, _f, item):
        overlay = Gtk.Overlay(width_request=self.tile_px, height_request=self.tile_h,
                              margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        overlay.add_css_class("thumb")
        if self.tile_px < TIGHT_TILE:
            overlay.add_css_class("tight")
        # the picture is centered in the room above the stars bar, so the empty space is even above and below it
        pic = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True, margin_bottom=THUMB_BAR)
        pic.set_size_request(self.tile_px, self.tile_h - THUMB_BAR)
        overlay.set_child(pic)
        info = Gtk.Box(valign=Gtk.Align.END, halign=Gtk.Align.FILL, spacing=2, height_request=THUMB_BAR)
        info.add_css_class("thumb-info")
        stars = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)   # a wider bar would widen the tile
        stars.add_css_class("stars")
        dots = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        info.append(stars)
        info.append(dots)
        overlay.add_overlay(info)
        badge = Gtk.Button(halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=4, margin_end=4, visible=False,
                           css_classes=["osd", "stack-badge"], tooltip_text="Open or close this stack")
        badge.connect("clicked", lambda _b: self.toggle_stack(item.get_item()))
        overlay.add_overlay(badge)
        spinner = Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, width_request=24, height_request=24)
        overlay.add_overlay(spinner)
        item.set_child(overlay)
        item._widgets = (pic, stars, dots, spinner)
        item._badge = badge
        overlay._item = item

    def _cell_bind(self, _f, item):
        photo = item.get_item()
        pic, stars, dots, spinner = item._widgets
        pic.set_paintable(photo.texture)

        def loading(*_a):
            spinner.set_visible(photo.texture is None and not photo.failed)

        def render(*_a):
            stars.set_text(("\u29c9%d " % photo.version if photo.version else "") + ("\u2691 " if photo.flagged else "") + rating_text(photo.rating, photo.rejected))
            child = dots.get_first_child()
            while child:
                nxt = child.get_next_sibling()
                dots.remove(child)
                child = nxt
            for name in photo.labels or []:
                dots.append(Gtk.Box(css_classes=["label-dot", "label-" + name], valign=Gtk.Align.CENTER))
            pic.set_opacity(0.45 if photo.rejected else 1.0)   # a rejected photo is dimmed
            pic.update_property([Gtk.AccessibleProperty.LABEL],
                                [describe_photo(os.path.basename(photo.path), photo.rating, photo.rejected, photo.labels, photo.flagged)])

        def stacked(*_a):
            item._badge.set_visible(photo.stack_count > 0)
            item._badge.set_label("\u29c9 %d" % photo.stack_count)

        render()
        loading()
        stacked()
        # a key press can change the photo while the cell is on screen
        item._handlers = [
            photo.connect("notify::texture", lambda p, _x, pic=pic: pic.set_paintable(p.texture)),
            photo.connect("notify::texture", loading),
            photo.connect("notify::failed", loading),
            photo.connect("notify::rating", render),
            photo.connect("notify::rejected", render),
            photo.connect("notify::labels", render),
            photo.connect("notify::flagged", render),
            photo.connect("notify::stack-count", stacked),
        ]
        self._bound.add(item)
        self._schedule_visible()

    # GTK makes (and binds) cells for several hundred of the photos besides the ones on screen (385 of 3000, even in a
    # bare GridView), and a thumbnail costs the engine about 50 ms: asking for all of them kept the first screen
    # waiting for ~20 s. Only the cells inside the viewport, and one row around it, ask.
    def _schedule_visible(self, tries=0):
        if getattr(self, "_visible_timer", 0):
            return
        def go():
            self._visible_timer = 0
            if self.scroll.get_height() <= 0 and tries < 50:      # not laid out yet: look again shortly
                self._schedule_visible(tries + 1)
            elif self._want_visible() == 0 and self._bound and tries < 40:
                # cells exist but none is laid out and mapped yet (the grid was just rebuilt): looking now would drop
                # every request still waiting, and nothing would ask again, leaving the loading wheels up for good
                self._schedule_visible(tries + 1)
            return GLib.SOURCE_REMOVE
        self._visible_timer = GLib.timeout_add(60 if tries == 0 else 100, go)

    def _want_visible(self):
        w, h = self.scroll.get_width(), self.scroll.get_height()
        pad = self.tile_px
        seen = []
        for item in list(self._bound):
            photo, cell = item.get_item(), item.get_child()
            if photo is None or cell is None:
                continue
            if cell.get_width() <= 0 or not cell.get_mapped():
                self.loader.unwant(photo)       # made by the grid but never laid out: no place on screen
                continue
            ok, r = cell.compute_bounds(self.scroll)
            if ok and r.get_x() + r.get_width() > -pad and r.get_x() < w + pad \
                    and r.get_y() + r.get_height() > -pad and r.get_y() < h + pad:
                seen.append((item.get_position(), photo))
            else:
                self.loader.unwant(photo)
        for _pos, photo in sorted(seen, reverse=True):       # the loader takes the newest request first: the top left goes first
            self.loader.want(photo)
        return len(seen)

    def _cell_unbind(self, _f, item):
        self._bound.discard(item)
        photo = item.get_item()
        if photo is not None:
            for h in getattr(item, "_handlers", []):
                photo.disconnect(h)
            item._handlers = []
            self.loader.unwant(photo)

    def picked_photos(self):
        """Only what is selected; empty when nothing is."""
        sel = self.selection.get_selection()
        return [self.store.get_item(sel.get_nth(k)) for k in range(sel.get_size())]   # only the picked ones are walked

    _merging = False

    def merge_selected(self, mode):
        """HDR merge or panorama stitch of the selected photos (in the order they are shown): a window asks for the settings,
        and the result is a new photo kept in the project, opened for editing. The sources are not changed."""
        what = "an HDR merge" if mode == "hdr" else "a panorama"
        photos = self.picked_photos()
        if len(photos) < 2:
            self.toast("Select the photos for %s first: Ctrl+click each one, or Shift+click a range" % what)
            return
        if self._merging:
            self.toast("A merge is already running")
            return
        ids = [p.imgid for p in photos]
        MergeDialog(mode, len(ids), on_done=lambda settings, hide: self._start_merge(mode, ids, settings, hide)).present(self)

    def _start_merge(self, mode, ids, settings, hide):
        self._merging = True
        self.toast("Merging %d photos…" % len(ids) if mode == "hdr" else "Stitching %d photos…" % len(ids))
        fut = self.busy_for(self.engine.call("merge_images", imgids=ids, mode=mode, settings=settings, hide_sources=hide))
        fut.add_done_callback(lambda f: GLib.idle_add(self._merged, f, mode))

    def merge_settings_action(self):
        """The photo in the editor, else the one photo selected."""
        if self.editor is not None:
            photo = self.editor.photo
        else:
            picked = self.picked_photos()
            if len(picked) != 1:
                self.toast("Select the merged photo whose settings you want to change")
                return
            photo = picked[0]
        self.edit_merge(photo)

    def write_xmp_selected(self):
        """Edits live in the project and no .xmp file is made beside the photos unless asked: this asks."""
        photos = self.selected_photos() if self.picked_photos() else []
        if not photos:
            self.toast("Select the photos to write XMP files for")
            return
        dlg = Adw.AlertDialog(heading="Write XMP files?", body="This puts a small .xmp file beside each of the %d selected photos, "
                              "holding its edits, rating and labels, for other programs to read. The photos themselves are not changed, "
                              "and your edits stay in the project either way." % len(photos))
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("write", "Write XMP files")
        dlg.set_response_appearance("write", Adw.ResponseAppearance.SUGGESTED)

        def answered(_d, r):
            if r != "write":
                return
            fut = self.engine.call("write_sidecars", imgids=[p.imgid for p in photos])

            def done(f):
                try:
                    res = f.result()
                    n = len(res.json["written"]) if not res.is_error else 0
                    GLib.idle_add(self.toast, "%d XMP file%s written" % (n, "" if n == 1 else "s") if not res.is_error else res.text)
                except EngineError as e:
                    GLib.idle_add(self.toast, str(e))
            fut.add_done_callback(done)
        dlg.connect("response", answered)
        dlg.present(self)

    def copy_with_edits(self):
        """The selected photos and their edits into a folder that imports anywhere, to move work to another computer."""
        photos = self.selected_photos() if self.picked_photos() else []
        if not photos:
            self.toast("Select the photos to copy")
            return
        dlg = Gtk.FileDialog(title="Copy %d photo%s with edits to" % (len(photos), "" if len(photos) == 1 else "s"),
                             initial_folder=folders.start())

        def chosen(d, r):
            try:
                folder = d.select_folder_finish(r).get_path()
            except GLib.Error:
                return
            fut = self.engine.call("copy_with_edits", imgids=[p.imgid for p in photos], destination=folder)

            def done(f):
                try:
                    res = f.result()
                    if res.is_error:
                        message = res.text
                    else:
                        n, missing = res.json["photos"], res.json["missing"]
                        message = "Copied %d photo%s with edits. Import that folder to bring them in." % (n, "" if n == 1 else "s")
                        if missing:
                            message += " %d could not be found." % missing
                except EngineError as e:
                    message = str(e)
                GLib.idle_add(self.toast, message)
            self.busy_for(fut).add_done_callback(done)
        dlg.select_folder(self, None, chosen)

    def ask_collection(self):
        """Put the selected photos in a collection, new or already there."""
        if not self.picked_photos():
            self.toast("Select the photos to add")
            return
        entry = Gtk.Entry(placeholder_text="Name of the collection", activates_default=True)
        dlg = Adw.AlertDialog(heading="Add to collection", body="A new name makes a new collection.", extra_child=entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("add", "Add")
        dlg.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("add")
        dlg.connect("response", lambda _d, r: r == "add" and albums.tag_name(entry.get_text())
                    and self.add_to_collection(albums.tag_name(entry.get_text())))
        dlg.present(self)

    def add_to_collection(self, tag):
        self._collection_call(tag, False, "Added to %s" % tag[len(albums.PREFIX):])

    def remove_from_collection(self):
        tag = getattr(self, "_tag", None) or ""
        if tag.startswith(albums.PREFIX):
            self._collection_call(tag, True, "Removed from %s" % tag[len(albums.PREFIX):])

    def _collection_call(self, tag, remove, said):
        photos = self.picked_photos()
        if not photos:
            self.toast("Select the photos first")
            return
        fut = self.engine.call("tag_images", imgids=[p.imgid for p in photos], tags=[tag], remove=remove)

        def done(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self.toast, str(e))
                return
            GLib.idle_add(self.toast, res.text if res.is_error else said)
            if not res.is_error:
                GLib.idle_add(self.refresh)
                if remove:
                    GLib.idle_add(self.reload)
        fut.add_done_callback(done)

    def remove_selected(self):
        """Take the selected photos out of the library; their files stay unless the trash is asked for."""
        photos = self.picked_photos()
        if not photos:
            self.toast("Select the photos to remove")
            return
        what = "this photo" if len(photos) == 1 else "these %d photos" % len(photos)
        dlg = Adw.AlertDialog(heading="Remove %s?" % what, body=(
            "Removing from the library forgets the edits, rating and labels and leaves the files where they are. "
            "Moving to the trash also puts the files in the system trash, where they can be got back from."))
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("remove", "Remove from library")
        dlg.add_response("trash", "Move to trash")
        dlg.set_response_appearance("trash", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")
        dlg.connect("response", lambda _d, r: r in ("remove", "trash") and self.remove_photos(photos, r == "trash"))
        dlg.present(self)

    def remove_photos(self, photos, trash):
        fut = self.engine.call("remove_images", imgids=[p.imgid for p in photos], trash=trash)

        def done(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self.toast, str(e))
                return
            if res.is_error:
                GLib.idle_add(self.toast, res.text)
                return
            GLib.idle_add(self._photos_removed, res.json, trash)
        fut.add_done_callback(done)

    def _photos_removed(self, answer, trash):
        gone = set(answer["removed"])
        if self.editor is not None and self.editor.photo.imgid in gone:
            self.close_editor()
        for imgid in gone:
            self._seen_thumbs.pop(imgid, None)
        self._cull_undo = [u for u in self._cull_undo if not any(p.imgid in gone for p, _old in u)]
        self.refresh()
        n, failed = len(gone), answer["failed"]
        if failed:
            Adw.AlertDialog(heading="Some photos could not be moved to the trash",
                            body="%d stayed in the library: %s\n\nThey can still be removed from the library, which leaves "
                                 "the files where they are." % (len(failed), failed[0]["error"])).present(self)
        elif n:
            self.toast("%d photo%s %s" % (n, "" if n == 1 else "s", "moved to the trash" if trash else "removed from the library"))
        return GLib.SOURCE_REMOVE

    def edit_merge(self, photo):
        """Open the settings of a merged photo again; making the merge again replaces the picture."""
        def got(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self.toast, str(e))
                return
            if res.is_error:
                GLib.idle_add(self.toast, "This photo was not made by a merge")
                return
            GLib.idle_add(self._show_merge_settings, photo, res.json)
        self.engine.call("get_merge", imgid=photo.imgid).add_done_callback(got)

    def _show_merge_settings(self, photo, rec):
        present = sum(1 for s in rec["sources"] if s["present"])
        if present < len(rec["sources"]):
            Adw.AlertDialog(heading="Cannot make this merge again", body="Some of the photos it was made from are no longer in the project.").present(self)
            return GLib.SOURCE_REMOVE
        MergeDialog(rec["mode"], len(rec["sources"]), rec["settings"], rec["hide_sources"], redo=True,
                    on_done=lambda settings, hide: self._remerge(photo, settings, hide)).present(self)
        return GLib.SOURCE_REMOVE

    def _remerge(self, photo, settings, hide):
        if self._merging:
            self.toast("A merge is already running")
            return
        self._merging = True
        self.toast("Making the merge again…")
        fut = self.busy_for(self.engine.call("remerge", imgid=photo.imgid, settings=settings, hide_sources=hide))

        def done(f):
            GLib.idle_add(self._remerged, f, photo)
        fut.add_done_callback(done)

    def _remerged(self, fut, photo):
        self._merging = False
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
        except EngineError as e:
            Adw.AlertDialog(heading="Could not make the merge again", body=str(e)).present(self)
            return GLib.SOURCE_REMOVE
        self.toast("Merge made again")
        self.drop_cached_preview(photo)
        photo.stale = True
        photo.queued = False
        self.refresh()
        if self.editor is not None and self.editor.photo.imgid == photo.imgid:
            self.editor.reload_picture()
        elif photo.wanted:
            self.loader.want(photo)
        return GLib.SOURCE_REMOVE

    def _merged(self, fut, mode):
        self._merging = False
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
            newid = res.json["imgid"]
        except (EngineError, ValueError, KeyError) as e:
            Adw.AlertDialog(heading="Could not merge the photos", body=str(e)).present(self)
            return GLib.SOURCE_REMOVE
        self.toast("%s done: %s" % ("HDR merge" if mode == "hdr" else "Panorama", os.path.basename(res.json["path"])))
        self.refresh()
        self.open_when_listed(newid)
        return GLib.SOURCE_REMOVE

    def open_when_listed(self, imgid):
        """Open a photo the engine just added, once the list, which is re-read in the background, has it."""
        tries = [0]

        def open_it():
            for i in range(self.store.get_n_items()):
                p = self.store.get_item(i)
                if p.imgid == imgid:
                    self.open_editor(p)
                    return GLib.SOURCE_REMOVE
            tries[0] += 1
            return GLib.SOURCE_CONTINUE if tries[0] < 40 else GLib.SOURCE_REMOVE
        GLib.timeout_add(150, open_it)

    def selected_photos(self):
        """What export acts on: the selection, or everything when nothing is selected."""
        return self.picked_photos() or [self.store.get_item(i)
                                        for i in range(self.store.get_n_items())]

    def lr_preset(self):
        photos = self.picked_photos()
        if not photos:
            self.toast("Select the photos to apply the preset to")
            return
        dlg = Gtk.FileDialog(title="Lightroom preset (.xmp or .lrtemplate)")
        flt = Gtk.FileFilter(name="Lightroom presets")
        for pat in ("*.xmp", "*.lrtemplate"):
            flt.add_pattern(pat)
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        dlg.set_filters(store)

        def chosen(d, r):
            try:
                path = d.open_finish(r).get_path()
            except GLib.Error:
                return
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    name, crs = parse_preset(fh.read(), path)
            except OSError as e:
                self.toast("Could not read that: %s" % e)
                return
            values, unmapped = to_values(crs, LR_TABLE, keep_neutral=True)
            curves = lr_curve_stack(crs)
            if not values and not curves:
                self.toast("That preset changes nothing Lighthouse has a slider for")
                return
            what = "Applied %s to" % (name or os.path.basename(path))
            note = (" (%d setting%s have no slider here)" % (len(unmapped), "" if len(unmapped) == 1 else "s")
                    if unmapped else "")
            # each photo keeps what the preset does not mention, so each is read first
            histories = [self.busy_for(self.engine.call("get_history", imgid=p.imgid)) for p in photos]

            def apply():
                try:
                    stacks_ = {p.imgid: curves + preset_stack(f.result().json, values) for p, f in zip(photos, histories)}
                except (EngineError, ValueError, TypeError, KeyError) as e:
                    self.toast("Could not apply: %s" % e)
                    return GLib.SOURCE_REMOVE
                self.clipboard_apply(photos, stacks_, what, note)
                return GLib.SOURCE_REMOVE

            histories[-1].add_done_callback(lambda _f: GLib.idle_add(apply))

        dlg.open(self, None, chosen)

    def clipboard_apply(self, photos, stack, what, note=""):
        """Apply `stack` to the photos; a dict gives each its own, by image id."""
        kept = self.keep_edits(photos)
        futures = [self.busy_for(self.engine.call("render", input={"imgid": p.imgid}, width=64, height=64,
                                              stack=stack[p.imgid] if isinstance(stack, dict) else stack))
                   for p in photos]

        def done(_f):
            try:
                [f.result() for f in futures]
            except EngineError as e:
                GLib.idle_add(self.toast, "Could not apply: %s" % e)
                return
            for p in photos:
                GLib.idle_add(self.photo_edited, p)
            GLib.idle_add(self.toast_undo, "%s %d photo%s%s" % (what, len(photos), "" if len(photos) == 1 else "s", note), kept)

        futures[-1].add_done_callback(done)

    def survey(self):
        photos = self.picked_photos()
        if len(photos) < 2:
            self.toast("Select two or more photos to compare")
            return
        self.nav.push(SurveyPage(self, photos))

    def print_selected(self):
        photos = self.picked_photos()
        if len(photos) != 1:
            self.toast("Select the one photo to print")
            return
        from .print_photo import print_photo
        self.toast("Preparing the print…")
        self.busy_begin()

        def printed(msg):
            self.busy_end()
            if msg:
                self.toast(msg)
        print_photo(self, photos[0], done=printed)

    def ask_gpx(self):
        """Choose a GPS track, then place the selected photos along it by when each was taken."""
        photos = self.picked_photos()
        if not photos:
            self.toast("Select the photos first")
            return
        kind = Gtk.FileFilter(name="GPS tracks (GPX)")
        kind.add_suffix("gpx")
        kinds = Gio.ListStore.new(Gtk.FileFilter)
        kinds.append(kind)
        dlg = Gtk.FileDialog(title="Choose a GPS track", filters=kinds)

        def chosen(d, res):
            try:
                path = d.open_finish(res).get_path()
            except GLib.Error:
                return
            self.apply_gpx(path, photos)

        dlg.open(self, None, chosen)

    def apply_gpx(self, path, photos):
        fut = self.engine.call("set_location", imgids=[p.imgid for p in photos], gpx=path)

        def done(f):
            try:
                res = f.result()
                said = res.text if res.is_error else (
                    "Placed %d photo%s" % (res.json["located"], "" if res.json["located"] == 1 else "s")
                    + (", %d taken outside the track" % res.json["outside"] if res.json["outside"] else ""))
            except (EngineError, ValueError) as e:
                said = str(e)
            GLib.idle_add(self.toast, said)

        fut.add_done_callback(done)

    def show_map(self):
        from .map_view import MapPage
        self.nav.push(MapPage(self))

    def select_imgids(self, ids):
        """Select the photos with these ids in the grid (the map's pins use it)."""
        want = set(ids)
        self.selection.unselect_all()
        for i in range(self.store.get_n_items()):
            if self.store.get_item(i).imgid in want:
                self.selection.select_item(i, False)

    def slideshow(self, shuffle=False):
        """Full-screen slideshow of the selected photos, or of everything in view when fewer than two are selected."""
        from .slideshow import SlideshowPage
        photos = self.picked_photos()
        if len(photos) < 2:
            photos = [self.store.get_item(i) for i in range(self.store.get_n_items())]
        if not photos:
            self.toast("No photos to show")
            return
        self.nav.push(SlideshowPage(self, photos, shuffle=shuffle))

    # -- copy and paste settings -----------------------------------------
    def copy_settings(self):
        photos = self.picked_photos()
        if len(photos) != 1:
            self.toast("Select the one photo to copy from")
            return
        photo = photos[0]
        name = os.path.basename(photo.path)

        def done(f):
            try:
                history = f.result().json
            except (EngineError, ValueError) as e:
                GLib.idle_add(self.toast, "Could not read the edits: %s" % e)
                return
            self.clipboard = stack_from_history(history if isinstance(history, list) else [])
            GLib.idle_add(self.toast, describe(len(self.clipboard), name))

        self.engine.call("get_history", imgid=photo.imgid).add_done_callback(done)

    def paste_settings(self, ops=None):
        """Paste the copied settings onto the selection; `ops` limits it to some modules."""
        photos = self.picked_photos()
        stack = getattr(self, "clipboard", None)
        if not stack:
            self.toast("Copy settings from a photo first")
            return
        if ops is not None:
            stack = only_sections(stack, ops)
            if not stack:
                self.toast("The copied settings have nothing in that group")
                return
        if not photos:
            self.toast("Select photos to paste onto")
            return
        if self.editor is not None:
            self.editor.save_now()
        self._bulk += 1
        kept = self.keep_edits(photos)
        futures = [self.busy_for(self.engine.call("render", input={"imgid": p.imgid}, width=64, height=64, stack=stack))
                   for p in photos]

        def done(_f):
            try:
                refused = [r.text for r in [f.result() for f in futures] if r.is_error]
            except EngineError as e:
                refused = [str(e)]
            GLib.idle_add(self._after_edit, photos)     # also when refused: some may have taken it
            GLib.idle_add(self._bulk_done)
            if refused:
                GLib.idle_add(self.toast, "Could not paste: %s" % refused[0])
                return
            GLib.idle_add(self.toast_undo, "Pasted settings onto %d photo%s" % (len(photos), "" if len(photos) == 1 else "s"), kept)

        futures[-1].add_done_callback(done)

    def toggle_auto_sync(self, action, _value=None):
        """Auto sync: edits made to any photo of the selection at this moment follow onto the others."""
        if action.get_state().get_boolean():
            self.sync_group = []
            action.set_state(GLib.Variant.new_boolean(False))
            self.toast("Auto sync is off")
            return
        photos = self.picked_photos()
        if len(photos) < 2:
            self.toast("Select two or more photos to sync")
            return
        self.sync_group = photos
        action.set_state(GLib.Variant.new_boolean(True))
        self.toast("Auto sync: edits to any of these %d photos are applied to the others" % len(photos))

    def sync_targets(self, photo):
        group = getattr(self, "sync_group", [])
        return [p for p in group if p.imgid != photo.imgid] if any(p.imgid == photo.imgid for p in group) else []

    def reset_edits(self):
        photos = self.picked_photos()
        if not photos:
            self.toast("Select photos first")
            return
        if self.editor is not None:
            self.editor.save_now()
        self._bulk += 1
        kept = self.keep_edits(photos)
        futures = [self.busy_for(self.engine.call("reset_history", imgid=p.imgid)) for p in photos]

        def done(_f):
            GLib.idle_add(self._after_edit, photos)
            GLib.idle_add(self._bulk_done)
            if any(f.exception() is not None or f.result().is_error for f in futures):
                GLib.idle_add(self.toast, "Could not reset every photo")
                return
            GLib.idle_add(self.toast_undo, "Reset the edits of %d photo%s" % (len(photos), "" if len(photos) == 1 else "s"), kept)

        futures[-1].add_done_callback(done)

    # -- library health ---------------------------------------------------
    def check_library(self):
        def done(f):
            try:
                report = f.result().json
            except (EngineError, ValueError) as e:
                GLib.idle_add(self.toast, "Could not check the library: %s" % e)
                return
            GLib.idle_add(self._health_report, report)

        self.toast("Checking the library…")
        self.busy_for(self.engine.call("check_library")).add_done_callback(done)

    def restore_library(self):
        """Pick a backup, then replace the library with it and close; the app is opened again afterwards."""
        def listed(f):
            try:
                info = f.result().json
            except (EngineError, ValueError) as e:
                GLib.idle_add(self.toast, "Could not list the backups: %s" % e)
                return
            GLib.idle_add(self._pick_backup, info)

        self.engine.call("list_library_backups").add_done_callback(listed)

    def _pick_backup(self, info):
        if not info.get("backups"):
            self.toast("There are no backups yet; one is made each day Lighthouse starts")
            return
        dlg = Gtk.FileDialog(title="Choose a library backup")
        dlg.set_initial_folder(Gio.File.new_for_path(os.path.dirname(info["backups"][0]["path"])))

        def chosen(d, r):
            try:
                path = d.open_finish(r).get_path()
            except GLib.Error:
                return
            self._confirm_restore(info["library"], path)
        dlg.open(self, None, chosen)

    def _confirm_restore(self, library, backup):
        try:
            n = check_backup(backup)
        except RestoreError as e:
            self.toast(str(e))
            return
        ask = Adw.AlertDialog(heading="Restore this backup?", body=(
            "The library will go back to how it was in this backup (%d photos). Photos imported and edits made "
            "since then disappear from the catalog; the files themselves are not touched. The current library "
            "is kept beside the backups, and Lighthouse closes so you can open it again." % n))
        ask.add_response("cancel", "Cancel")
        ask.add_response("restore", "Restore and close")
        ask.set_response_appearance("restore", Adw.ResponseAppearance.DESTRUCTIVE)

        def answered(_d, response):
            if response != "restore":
                return
            self.loader.stop()
            self.builder.stop()
            self.engine.close()
            try:
                kept = restore(library, backup)
            except (RestoreError, OSError) as e:
                Adw.AlertDialog(heading="Could not restore", body=str(e)).present(self)
                return
            done = Adw.AlertDialog(heading="Library restored", body="The library you had is kept as %s. "
                                                                  "Open Lighthouse again to use the restored one." % kept)
            done.add_response("ok", "Close")
            done.connect("response", lambda *_a: self.get_application().quit())
            done.present(self)
        ask.connect("response", answered)
        ask.present(self)

    def _health_report(self, report):
        missing = report.get("missing", [])
        if report.get("database") != "ok":
            self.toast("The library database reports a problem: %s" % report.get("database"))
        elif not missing:
            self.toast("The library is healthy: %d photos, none missing" % report.get("images", 0))
        else:
            roll = missing[0]["film_roll"]
            count = sum(1 for m in missing if m["film_roll"] == roll)
            folder = os.path.dirname(missing[0]["path"])
            dlg = Adw.AlertDialog(
                heading="%d photo%s missing" % (len(missing), "" if len(missing) == 1 else "s"),
                body="%d of them were in %s, which has moved or been deleted. "
                     "If the folder moved, point Lighthouse at its new place." % (count, folder))
            dlg.add_response("close", "Close")
            dlg.add_response("find", "Find the folder…")
            dlg.set_response_appearance("find", Adw.ResponseAppearance.SUGGESTED)
            dlg.connect("response", lambda _d, r: r == "find" and self._relink(roll))
            dlg.present(self)
        return GLib.SOURCE_REMOVE

    def _relink(self, roll):
        picker = Gtk.FileDialog(title="Where is the folder now?")

        def chosen(d, r):
            try:
                path = d.select_folder_finish(r).get_path()
            except GLib.Error:
                return

            def done(f):
                try:
                    res = f.result()
                except EngineError as e:
                    GLib.idle_add(self.toast, "Could not relink: %s" % e)
                    return
                if res.is_error:
                    GLib.idle_add(self.toast, res.text)
                else:
                    GLib.idle_add(self.toast, "Relinked: %d photos found there" % res.json["found"])
                    GLib.idle_add(self.refresh)

            self.busy_for(self.engine.call("relink_film_roll", film_roll=roll, folder=path)).add_done_callback(done)

        picker.select_folder(self, None, chosen)

    def _on_window_key(self, _ctl, keyval, _code, state):
        """F11 full screen and F1 the shortcut list work everywhere; Tab hides the library sidebar from the grid."""
        if keyval == Gdk.KEY_F11:
            self.set_fullscreened(not self.is_fullscreen())
            return True
        if keyval == Gdk.KEY_F1 or (keyval in (Gdk.KEY_question, Gdk.KEY_slash) and state & Gdk.ModifierType.CONTROL_MASK):
            self.show_shortcuts()
            return True
        if keyval in (Gdk.KEY_I, Gdk.KEY_i) and state & Gdk.ModifierType.CONTROL_MASK and state & Gdk.ModifierType.SHIFT_MASK:
            self._on_import(None)
            return True
        if self.editor is not None and keyval in (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down) \
                and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK) \
                and not isinstance(self.get_focus(), Gtk.Editable):
            return self.editor.step_photo(keyval)       # always the picture: never a slider, button or the strip
        if self.editor is not None and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            # the filmstrip below the photo has the focus as often as the photo does, and keys there never reach the editor
            focus = self.get_focus()
            if focus is None or not (isinstance(focus, Gtk.Editable) or focus.is_ancestor(self.editor)):
                if keyval in (Gdk.KEY_i, Gdk.KEY_I):
                    self.editor.toggle_info()
                    return True
                if keyval in (Gdk.KEY_F8, Gdk.KEY_Tab):
                    self.editor.panel_btn.set_active(not self.editor.panel_btn.get_active())
                    return True
            # every other editor key (arrows, ratings, Esc, zoom ...) works from the filmstrip or with nothing focused too
            if (focus is None or not (isinstance(focus, (Gtk.Editable, Gtk.Scale, Gtk.Button, Gtk.ToggleButton))
                                      or focus.is_ancestor(self.editor))) \
                    and keyval not in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
                if self.editor._on_key(None, keyval, _code, state):
                    return True
        focus = self.get_focus()
        if keyval == Gdk.KEY_Escape and self.editor is None and self._sidebar_hidden and self._room != "narrow" \
                and self.get_visible_dialog() is None and (focus is None or focus.get_native() is self):
            self._sidebar_hidden = False            # hidden with Tab: beside the photos again, not in their place
            self._fit_sidebar()
            return True
        if keyval == Gdk.KEY_Tab and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK) \
                and self.editor is None and self._focus_in_grid():
            self._sidebar_hidden = not self.split.get_collapsed()
            if self._room == "narrow" and not self._sidebar_hidden:
                self.split.set_show_content(False)       # no room beside the photos: the folders come instead of them
                return True
            self._fit_sidebar()
            GLib.idle_add(self.grid.grab_focus)      # else the focus lands on the search box and the next Tab walks on
            return True
        return False

    def _focus_in_grid(self):
        """True unless the focus is in a text box or on a header button, where Tab keeps its usual meaning."""
        focus = self.get_focus()
        if focus is None:
            return True
        return not isinstance(focus, Gtk.Editable) and not focus.is_ancestor(self.content_header) \
            and not focus.is_ancestor(self.roll_list)

    def show_shortcuts(self):
        dlg = Adw.Dialog(title="Keyboard shortcuts", content_width=460, content_height=560)
        page = Adw.PreferencesPage()
        for heading, rows in SHORTCUTS:
            group = Adw.PreferencesGroup(title=heading)
            for keys, what in rows:
                group.add(self._shortcut_row(keys, what))
            page.add(group)
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(Adw.HeaderBar())
        dlg.set_child(view)
        dlg.present(self)

    @staticmethod
    def _shortcut_row(keys, what):
        row = Adw.ActionRow(title=what)
        row.add_suffix(Gtk.Label(label=keys, css_classes=["dim-label", "monospace"]))
        return row

    def copy_path(self):
        photos = self.picked_photos()
        if photos:
            self.get_clipboard().set("\n".join(p.path for p in photos))
            self.toast("Copied %s" % ("the path" if len(photos) == 1 else "%d paths" % len(photos)))

    def invert_selection(self):
        sel = self.selection
        n = self.store.get_n_items()
        for i in range(n):
            if sel.is_selected(i):
                sel.unselect_item(i)
            else:
                sel.select_item(i, False)

    def undo_cull(self):
        """Ctrl+Z in the grid: put back the stars, flag, reject and labels the last change replaced."""
        if not self._cull_undo:
            self.toast("Nothing to undo")
            return
        if isinstance(self._cull_undo[-1], KeptEdits):
            self._put_back(self._cull_undo[-1])
            return
        entries = self._cull_undo.pop()
        items = [(p.imgid, old, state_of(p)) for p, old in entries]
        for p, old in entries:
            p.rating, p.rejected, p.labels, p.flagged = old[0], old[1], list(old[2]), old[3]
        futures = [self.engine.call(tool, **args) for tool, args in undo_calls(items)]

        def done(_f):
            try:
                bad = [f.result() for f in futures if f.result().is_error]
            except EngineError as e:
                GLib.idle_add(self._cull_failed, str(e))
                return
            if bad:
                GLib.idle_add(self._cull_failed, bad[0].text)
            else:
                GLib.idle_add(self.refresh_counts)
        if futures:
            futures[-1].add_done_callback(done)
        if self.filter.unrated:
            GLib.timeout_add(600, lambda: self.reload() or GLib.SOURCE_REMOVE)    # photos that left the cull list return
        self.toast("Undid the last change to %d photo%s" % (len(entries), "" if len(entries) == 1 else "s"))

    def _on_grid_key(self, _ctl, keyval, _code, state):
        if keyval == Gdk.KEY_Escape and self.editor is not None:
            self.close_editor()
            return True
        ctrl_shift = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
        if keyval in (Gdk.KEY_a, Gdk.KEY_A) and state & Gdk.ModifierType.CONTROL_MASK:
            if state & Gdk.ModifierType.SHIFT_MASK:
                self.selection.unselect_all()
            else:
                self.selection.select_all()
            return True
        if keyval in (Gdk.KEY_Home, Gdk.KEY_End, Gdk.KEY_KP_Home, Gdk.KEY_KP_End) and self.editor is None:
            n = self.store.get_n_items()
            if n:
                pos = 0 if keyval in (Gdk.KEY_Home, Gdk.KEY_KP_Home) else n - 1
                if not state & Gdk.ModifierType.SHIFT_MASK:
                    self.selection.unselect_all()
                self.selection.select_item(pos, False)
                self.grid.scroll_to(pos, Gtk.ListScrollFlags.FOCUS, None)    # first and last photo, not the ends of a row
            return True
        if keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete) and self.editor is None:
            self.remove_selected()
            return True
        if keyval in (Gdk.KEY_b, Gdk.KEY_B) and not state & Gdk.ModifierType.CONTROL_MASK and self.editor is None:
            self.add_to_collection(albums.QUICK)
            return True
        if keyval in (Gdk.KEY_i, Gdk.KEY_I) and state & Gdk.ModifierType.CONTROL_MASK:
            self.invert_selection()
            return True
        if keyval in (Gdk.KEY_z, Gdk.KEY_Z) and state & Gdk.ModifierType.CONTROL_MASK:
            self.undo_cull()
            return True
        if keyval in (Gdk.KEY_n, Gdk.KEY_N) and not state & Gdk.ModifierType.CONTROL_MASK:
            self.survey()
            return True
        chords = {Gdk.KEY_bracketleft: "rotate-left", Gdk.KEY_bracketright: "rotate-right"}
        if state & Gdk.ModifierType.CONTROL_MASK and keyval in chords and self.editor is None:
            self.activate_action("win." + chords[keyval], None)
            return True
        if keyval in (Gdk.KEY_k, Gdk.KEY_K) and state & Gdk.ModifierType.CONTROL_MASK:
            self.edit_info()
            return True
        if keyval == Gdk.KEY_apostrophe and state & Gdk.ModifierType.CONTROL_MASK:
            self.make_virtual_copy()
            return True
        if (state & ctrl_shift) == Gdk.ModifierType.CONTROL_MASK and keyval in (Gdk.KEY_e, Gdk.KEY_E) and self.editor is None:
            self.activate_action("win.export-selected", None)
            return True
        if (state & ctrl_shift) == ctrl_shift and keyval in (Gdk.KEY_e, Gdk.KEY_E):
            self.export_again()
            return True
        if (state & ctrl_shift) == ctrl_shift and keyval in (Gdk.KEY_s, Gdk.KEY_S):
            self.sync_settings()
            return True
        if keyval in (Gdk.KEY_l, Gdk.KEY_L) and not state & Gdk.ModifierType.CONTROL_MASK and self.editor is None:
            self.lights_out()
            return True
        if (state & ctrl_shift) == ctrl_shift and keyval in (Gdk.KEY_C, Gdk.KEY_c, Gdk.KEY_V, Gdk.KEY_v):
            (self.copy_settings if keyval in (Gdk.KEY_C, Gdk.KEY_c) else self.paste_settings)()
            return True
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        char = chr(keyval) if 0 < keyval < 128 else ""
        action = action_for(char) if char else None
        if action is None:
            return False
        photos = self.picked_photos()
        if photos:
            self.cull(photos, action)
            self.advance_after(photos, caps=bool(state & Gdk.ModifierType.LOCK_MASK))
        else:
            self.toast("Select photos first")
        return True

    def cull(self, photos, action):
        """Rate, reject or label `photos`: shown at once, then sent to the engine."""
        calls, after = plan(photos, action)
        self._cull_undo.append([(p, state_of(p)) for p in photos])
        del self._cull_undo[:-50]
        if action[0] == "flag":
            now = not all(p.flagged for p in photos)
            for p in photos:
                p.flagged = now
        for p in photos:
            p.rating, p.rejected, p.labels = after[p.imgid]
        self._cull_twins(photos)
        futures = [self.engine.call(tool, **args) for tool, args in calls]
        if self.filter.unrated and action[0] in ("rating", "reject"):
            self._cull_advance([p for p in photos if after[p.imgid] != (0, False, list(p.labels or []))])

        def done(_f):
            try:
                bad = [f.result() for f in futures if f.result().is_error]
            except EngineError as e:
                GLib.idle_add(self._cull_failed, str(e))
                return
            if bad:
                GLib.idle_add(self._cull_failed, bad[0].text)
            else:
                GLib.idle_add(self.refresh_counts)

        if futures:
            futures[-1].add_done_callback(done)

    def _cull_twins(self, photos):
        """The list may hold another object for a photo than the one culled (the editor keeps its own across a
        reload): give every one the same marks, so the next click toggles what is on screen."""
        by_id = {p.imgid: p for p in photos}
        others = [self.store.get_item(i) for i in range(self.store.get_n_items())]
        if self.editor is not None:
            others.append(self.editor.photo)
        for q in others:
            p = by_id.get(q.imgid)
            if p is not None and q is not p:
                q.flagged, q.rating, q.rejected, q.labels = p.flagged, p.rating, p.rejected, p.labels

    def _cull_advance(self, decided):
        """Cull mode: decided photos leave the list; an editor open on one moves to the next undecided photo."""
        if not decided:
            return
        gone = {p.imgid for p in decided}
        opened = self.editor.photo if self.editor is not None else None
        nxt = None
        if opened is not None and opened.imgid in gone:
            n = self.store.get_n_items()
            start = next((i for i in range(n) if self.store.get_item(i) is opened), n)
            nxt = next((self.store.get_item(i) for i in range(start + 1, n)
                        if self.store.get_item(i).imgid not in gone), None)
        for i in reversed(range(self.store.get_n_items())):
            if self.store.get_item(i).imgid in gone:
                self.store.remove(i)
        self.count_label.set_text("%d photo%s" % (self.store.get_n_items(), "" if self.store.get_n_items() == 1 else "s"))
        if opened is not None and opened.imgid in gone:
            if nxt is not None:
                self.open_editor(nxt)
            else:
                self.close_editor()
                self.toast("Nothing left to cull")

    def _cull_failed(self, message):
        self.toast("Could not save that: %s" % message)
        self.refresh()      # show what the library really holds
        return GLib.SOURCE_REMOVE

    def _on_export(self, _btn):
        photos = self.selected_photos()
        if photos:
            self.export(photos)

    def export(self, photos):
        ExportDialog(self, photos).present(self)

    def busy_begin(self):
        """Show the spinner in the header bar for as long as anything slow runs (a count, so two jobs at once keep it
        up until both are done). Main thread only."""
        self._busy = getattr(self, "_busy", 0) + 1
        self.busy_spinner.set_visible(True)

    def busy_end(self):
        self._busy = max(0, getattr(self, "_busy", 1) - 1)
        if not self._busy:
            self.busy_spinner.set_visible(False)
        return GLib.SOURCE_REMOVE

    def busy_for(self, future):
        """Spin while this engine request is outstanding; hands the future back."""
        self.busy_begin()
        future.add_done_callback(lambda _f: GLib.idle_add(self.busy_end))
        return future

    def toast(self, message):
        self._show_toast(Adw.Toast(title=message))

    _toast = None

    def _show_toast(self, toast):
        """The newest message at once: left to themselves they wait in line, long after what they tell of."""
        if self._toast is not None:
            self._toast.dismiss()
        self._toast = toast
        toast.set_priority(Adw.ToastPriority.HIGH)      # the offer to import a card steps aside and comes back
        self.toasts.add_toast(toast)

    def keep_edits(self, photos):
        """Ask the engine to remember the edits of photos about to be changed. For toast_undo, once they are."""
        return photos, self.engine.call("keep_history", imgids=[p.imgid for p in photos])

    def toast_undo(self, message, kept):
        """Say what was done to several photos at once, with a button that takes it back; Ctrl+Z in the grid does too."""
        photos, asked = kept
        try:
            edits = {e["imgid"]: e for e in asked.result().json}
        except (EngineError, ValueError, TypeError, KeyError):
            self.toast(message)
            return GLib.SOURCE_REMOVE
        step = KeptEdits((p, edits[p.imgid]) for p in photos if p.imgid in edits)
        # what the change left, so that taking it back does not also take back what is done to a photo afterwards
        step.marks = self.engine.call("history_marks", imgids=[p.imgid for p, _edits in step])
        self._cull_undo.append(step)
        del self._cull_undo[:-50]
        toast = Adw.Toast(title=message, button_label="Undo", timeout=10)
        toast.connect("button-clicked", lambda *_a: self._put_back(step))
        self._show_toast(toast)
        return GLib.SOURCE_REMOVE

    def _now(self, photos):
        """The list may hold other objects for the same photos since a reload."""
        shown = {p.imgid: p for p in self.store}
        return [shown.get(p.imgid, p) for p in photos]

    def _put_back(self, step):
        """Give the photos of a KeptEdits the edits they had."""
        if not any(u is step for u in self._cull_undo):
            return                          # Ctrl+Z was quicker
        self._cull_undo = [u for u in self._cull_undo if u is not step]
        if self.editor is not None:
            self.editor.save_now()
        now = self.busy_for(self.engine.call("history_marks", imgids=[p.imgid for p, _edits in step]))
        now.add_done_callback(lambda _f: GLib.idle_add(self._put_back_unless_edited, step, now))

    def _put_back_unless_edited(self, step, now):
        since = edited_since(step.marks, now)
        todo = [(p, edits) for p, edits in step if p.imgid not in since]
        left = "" if not since else "%d edited since %s left as %s" % (
            len(since), "was" if len(since) == 1 else "were", "it is" if len(since) == 1 else "they are")
        if not todo:
            self.toast("Nothing undone: " + left)
            return GLib.SOURCE_REMOVE
        futures = [self.busy_for(self.engine.call("reset_history", **edits)) for _p, edits in todo]

        def done(_f):
            bad = [f for f in futures if f.exception() is not None or f.result().is_error]
            message = "Could not undo: the edits from before are gone" if bad else \
                "Undid the change to %d photo%s" % (len(todo), "" if len(todo) == 1 else "s") + (left and "; " + left)
            GLib.idle_add(self.toast, message)
            GLib.idle_add(lambda: self._after_edit(self._now([p for p, _edits in todo])))
        futures[-1].add_done_callback(done)
        return GLib.SOURCE_REMOVE

    def _on_drop(self, _target, files, _x, _y):
        """A dropped folder is imported whole, dropped pictures by themselves."""
        folders, pictures = [], []
        for f in files.get_files():
            path = f.get_path()
            if not path:
                continue
            (folders if os.path.isdir(path) else pictures).append(path)
        for folder in folders:
            self.import_folder(folder)
        if pictures:
            self.import_paths(pictures)
        return bool(folders or pictures)

    def _photo_at(self, x, y):
        """The photo under a point of the grid, as (its place in the list, the photo), or (None, None)."""
        w = self.grid.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not self.grid:
            # the margin around a cell's picture belongs to the grid's own wrapper, one above the cell
            item = getattr(w, "_item", None) or getattr(w.get_first_child(), "_item", None)
            if item is not None and item.get_item() is not None:
                return item.get_position(), item.get_item()
            w = w.get_parent()
        return None, None

    def _on_strip_click(self, gesture, n_press, x, y):
        """In the editor's filmstrip a plain click opens the photo. (The grid's own single-click activation ignores Ctrl
        and Shift, so picking several photos for an HDR merge or a panorama would not work with it.)"""
        mods = gesture.get_current_event_state()
        if self.editor is None or n_press != 1 or mods & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            return
        got = self.scroll.translate_coordinates(self.grid, x, y)
        _pos, photo = self._photo_at(*got) if got else (None, None)
        if photo is not None and photo is not self.editor.photo:
            self.open_editor(photo)

    def _on_middle_click(self, gesture, _n, x, y):
        """A middle click flags the photo under the pointer (or takes the flag off)."""
        _pos, photo = self._photo_at(x, y)
        if photo is not None:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.cull([photo], ("flag",))

    def _photo_menu(self, picked):
        """What can be done with the picked photos, in groups, what is done to the files themselves in one place."""
        def group(*items):
            menu = Gio.Menu()
            for label, action in items:
                if isinstance(action, str):
                    menu.append(label, "win." + action)
                else:
                    menu.append_submenu(label, action)
            return menu

        stars = group(*[("\u2605" * n or "No stars", "mark::%d" % n) for n in range(6)])
        colors = group(*[(name.capitalize(), "label-photos::" + name) for name in COLORS])
        collections = group(("Add to collection\u2026", "add-to-collection"), ("Add to Quick Collection (B)", "quick-collection"))
        if (getattr(self, "_tag", None) or "").startswith(albums.PREFIX):
            collections.append("Remove from this collection", "win.remove-from-collection")
        files = group(("Rename files…", "rename-photos"), ("Move to another folder…", "move-photos"),
                      ("Change capture time…", "capture-time"), ("Copy file path", "copy-path"))
        menu = Gio.Menu()
        for part in (group(("Open", "open-selected")),
                     group(("Rating", stars), ("Color label", colors),
                           ("Remove flag" if all(p.flagged for p in picked) else "Flag as pick", "mark::p"),
                           ("Remove reject" if all(p.rejected for p in picked) else "Reject", "mark::x")),
                     group(("Copy settings", "copy-settings"), ("Paste settings", "paste-settings"),
                           ("Apply a preset…", "apply-preset"), ("Reset edits", "reset-edits")),
                     group(("Rotate and flip", more.transform_menu()), ("Stacks", stack_menu()), ("Collections", collections),
                           ("Make virtual copy", "virtual-copy"), ("AI Denoise\u2026", "ai-denoise"), ("Super Resolution\u2026", "ai-enlarge"),
                           ("Title, caption and keywords…", "info")),
                     group(("Export…", "export-selected"), ("Edit in another app…", "edit-external"),
                           ("Show in folder", "show-in-folder"), ("Files", files)),
                     group(("Remove or move to trash\u2026", "remove-photos"))):
            menu.append_section(None, part)
        return menu

    def _on_right_click(self, gesture, _n, x, y):
        """The photo menu, where the pointer is, for the photo under it: a photo outside the selection becomes the selection."""
        pos, photo = self._photo_at(x, y)
        if photo is not None and not self.selection.is_selected(pos):
            self.selection.unselect_all()
            self.selection.select_item(pos, True)
        picked = self.picked_photos()
        if not picked:
            return
        pop = Gtk.PopoverMenu(menu_model=self._photo_menu(picked), has_arrow=False)
        # not parented to the grid, whose origin can sit scrolled off, nor to the scrolled window, which takes the arrow keys
        got = self.grid.translate_coordinates(self.toasts, x, y)
        sx, sy = got if got else (x, y)
        pop.set_parent(self.toasts)
        rect = Gdk.Rectangle()          # the positional constructor leaves every field at zero
        rect.x, rect.y, rect.width, rect.height = int(sx), int(sy), 1, 1
        pop.set_pointing_to(rect)
        # beside the pointer it can slide up where there is no room below; under it, it would be cut short
        pop.set_position(Gtk.PositionType.RIGHT)
        pop.set_valign(Gtk.Align.START)

        def closed(p):
            if self.editor is None and self.get_visible_dialog() is None:
                self.grid.grab_focus()              # else it goes to the first button of the window
            GLib.idle_add(p.unparent)               # else every click leaves one behind
        pop.connect("closed", closed)
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)              # else the photo takes the keyboard from the menu
        pop.popup()

    def show_in_folder(self):
        photos = self.picked_photos()
        if photos:
            Gtk.FileLauncher.new(Gio.File.new_for_path(photos[0].path)).open_containing_folder(self, None, None)

    def _on_activate_photo(self, _grid, position):
        photo = self.store.get_item(position)
        if photo is not None:
            self.open_editor(photo)

    def _on_strip_wheel(self, _ctrl, _dx, dy):
        """The mouse wheel moves the filmstrip sideways (a vertical wheel has nothing to scroll in a one row strip)."""
        if self.editor is None:
            return False
        adj = self.scroll.get_hadjustment()
        adj.set_value(adj.get_value() + dy * (self.tile_px + 12))
        return True

    _strip_file = os.path.join(GLib.get_user_config_dir(), "lighthouse-gtk-strip")

    @property
    def strip_px(self):
        if getattr(self, "_strip_px", None) is None:
            try:
                self._strip_px = min(max(int(open(self._strip_file).read().strip()), STRIP_MIN_PX), STRIP_MAX_PX)
            except (OSError, ValueError):
                self._strip_px = STRIP_TILE_PX
        return self._strip_px

    def _save_strip_px(self):
        try:
            with open(self._strip_file, "w") as f:
                f.write(str(self.strip_px))
        except OSError:
            pass

    def _resize_strip(self, px):
        self._strip_px = int(min(max(px, STRIP_MIN_PX), STRIP_MAX_PX))
        self._fit_strip()

    def _fit_strip(self):
        self.set_tile_size(self.strip_px)
        h = self.tile_px + 12 + 18                      # a tile, its margins and the scrollbar
        self.scroll.set_min_content_height(h)
        self.scroll.set_max_content_height(h)
        self.scroll.set_size_request(-1, h)
        self.stack.set_size_request(-1, h)

    def _order_photos(self, key):
        """Put the photos in another order, keeping the selection."""
        photos = [self.store.get_item(i) for i in range(self.store.get_n_items())]
        ordered = sorted(photos, key=key)
        if ordered == photos:
            return
        picked = {p.imgid for p in self.picked_photos()}
        self.store.splice(0, len(photos), ordered)
        self.selection.unselect_all()
        for i, p in enumerate(ordered):
            if p.imgid in picked:
                self.selection.select_item(i, False)

    def _set_strip(self, on):
        """While editing, the grid is one row of thumbnails that scrolls sideways (the wheel moves it too, as a
        scrolled window with only a horizontal scrollbar turns the wheel sideways); otherwise it wraps and scrolls down."""
        self.loader.in_order = on
        # the filmstrip runs from the oldest picture to the newest; the grid has the order chosen for it
        self._order_photos(filters.strip_key if on else lambda p: p.place)
        if on:
            if getattr(self, "_grid_tile_px", None) is None:
                self._grid_tile_px = self.tile_px           # the strip uses small tiles; the grid's size comes back afterwards
            self.strip_grip.set_visible(True)
            self.grid.set_single_click_activate(False)      # Ctrl and Shift pick several; _on_strip_click opens on a plain click
            self.grid.set_orientation(Gtk.Orientation.HORIZONTAL)   # fills a column first, so with one row per column a single row
            self.grid.set_min_columns(1)
            self.grid.set_max_columns(1)
            self.scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
            self.scroll.set_vexpand(False)                    # else the single row is stretched to the height it is given
            self.scroll.set_propagate_natural_height(False)   # its height is the one set in _fit_strip, not the grid's own
            self.stack.set_vexpand(False)                     # the strip is as tall as its row, the photo takes the rest
            self._fit_strip()
        else:
            self.strip_grip.set_visible(False)
            self.grid.set_single_click_activate(False)
            self.stack.set_vexpand(True)
            if getattr(self, "_grid_tile_px", None) is not None:
                self.set_tile_size(self._grid_tile_px)
                self._grid_tile_px = None
            self.grid.set_orientation(Gtk.Orientation.VERTICAL)
            self.grid.set_min_columns(2)
            self.grid.set_max_columns(12)
            self.scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            self.scroll.set_vexpand(True)
            self.scroll.set_propagate_natural_height(False)
            self.scroll.set_min_content_height(-1)
            self.scroll.set_max_content_height(-1)
            self.scroll.set_size_request(-1, -1)
            self.stack.set_size_request(-1, -1)

    _tablet_wants = None       # a photo picked on a tablet, waiting for the grid to list it

    def _tablet(self, params):
        """What a tablet is doing (see data/remote): its sliders, or the photo it works on. The tablet shows no
        picture, so a photo picked or changed there is brought up here."""
        imgid = params.get("imgid")
        if params.get("open") and (self.editor is None or self.editor.photo.imgid != imgid):
            if not self._open_for_tablet(imgid) and self._tablet_wants != imgid:
                self._tablet_wants = imgid
                self._show_all_photos()        # it is in another folder, or filtered away
        ed = self.editor
        if ed is None or ed.photo.imgid != imgid:
            return GLib.SOURCE_REMOVE
        if params.get("reload"):
            ed.reread()
        elif params.get("kept"):
            ed.tablet_kept(params["kept"])
        elif params.get("values") or params.get("mask"):
            ed.apply_live(params.get("values") or {}, params.get("before"), bool(params.get("undo")), params.get("mask"))
        return GLib.SOURCE_REMOVE

    def _open_for_tablet(self, imgid):
        for i in range(self.store.get_n_items()):
            if self.store.get_item(i).imgid == imgid:
                self.open_editor(self.store.get_item(i), tell=False)
                return True
        return False

    def _show_all_photos(self):
        self._clear_filter(None)
        self.search_entry.set_text("")
        self.filter.text = ""
        self._roll = self._tag = self._view = None
        row = self.roll_list.get_row_at_index(0)
        if row is not None and self.roll_list.get_selected_row() is not row:
            self.roll_list.select_row(row)      # lists the photos as it goes
        else:
            self.reload()

    def open_editor(self, photo, tell=True):
        if self.editor is not None:
            if self.editor.photo.imgid != photo.imgid:
                self.previous_photo = self.editor.photo
            self.editor.close()
        self.editor = EditorPage(self, photo)
        if tell:
            self.engine.live(imgid=photo.imgid, open=True)     # a tablet goes to the same photo
        self.editor_slot.set_child(self.editor)
        self.editor_slot.set_visible(True)
        self.content_header.set_visible(False)     # the editor has its own bar; one set of window buttons
        self._fit_sidebar()
        self.stack.set_vexpand(False)
        self._set_strip(True)
        if os.environ.get("LIGHTHOUSE_DEBUG_LAYOUT"):
            def dump():
                for n, w in (("slot", self.editor_slot), ("stack", self.stack), ("scroll", self.scroll), ("grid", self.grid)):
                    print(n, "h", w.get_height(), "vexpand", w.get_vexpand(), "computed", w.compute_expand(Gtk.Orientation.VERTICAL),
                          "min/nat", w.measure(Gtk.Orientation.VERTICAL, -1)[:2], flush=True)
                return False
            GLib.timeout_add(3000, dump)
        self._mark_in_strip(photo)
        self._focus_editor()
        GLib.idle_add(self._focus_editor)           # the first grab can come before the page is shown
        GLib.timeout_add(250, self._focus_editor)

    def _mark_in_strip(self, photo):
        """The filmstrip highlights the open photo and scrolls it into view, wherever the photo was opened from."""
        i = self._position(photo)
        if i is not None:
            self.selection.unselect_all()
            self.selection.select_item(i, True)
            GLib.idle_add(lambda: self.grid.scroll_to(i, Gtk.ListScrollFlags.NONE, None) or GLib.SOURCE_REMOVE)

    def _focus_editor(self):
        """Give the photo the keyboard focus unless the person is typing or has chosen a control."""
        ed = self.editor
        if ed is not None:
            f = self.get_focus()
            if f is None or not (isinstance(f, (Gtk.Editable, Gtk.Scale)) or f.is_ancestor(ed) and f is not ed):
                ed.set_focusable(True)
                ed.grab_focus()
        return GLib.SOURCE_REMOVE

    def close_editor(self):
        if self.editor is not None:
            self.previous_photo = self.editor.photo
            self.editor.close()
            self.editor = None
        self.editor_slot.set_child(None)
        self.editor_slot.set_visible(False)
        self.content_header.set_visible(True)
        self._fit_sidebar()
        self._set_strip(False)
        self.stack.set_vexpand(True)
        self.grid.grab_focus()
        if getattr(self, "_view", None) == "edited":
            self.reload()          # a photo reset while open no longer belongs here

    def open_neighbor(self, photo, delta):
        i = self._position(photo)
        if i is not None and 0 <= i + delta < self.store.get_n_items():
            self.open_editor(self.store.get_item(i + delta))

    # -- the next photos, rendered ahead --------------------------------
    _edit_count = 0
    _CACHE_MAX_PHOTOS = 60          # past this the renders cost more (network reads) than they save
    _SEEN_THUMBS = 800           # thumbnails held in memory beyond the ones listed

    def _cache_budget(self):
        """Bytes of rendered pictures worth keeping: they are files on the local disk (see render_cache), not memory,
        so this is a tenth of the free disk space (256 MB to 4 GB)."""
        cache = getattr(self, "_pre_cache", None)
        return render_cache.disk_budget(os.path.dirname(cache.path) if cache is not None else render_cache.default_dir())

    def _position(self, photo):
        found, i = self.store.find(photo)       # looked for in C: a Python loop over thousands was felt
        return i if found else None

    def _picture_cache(self):
        if not hasattr(self, "_pre_cache"):
            self._pre_cache = render_cache.RenderCache()
            self._pre_busy = False
        return self._pre_cache

    def keep_preview(self, photo, data):
        """The finished picture the editor is showing: going back to this photo shows it at once."""
        c = self._picture_cache()
        c[photo.imgid] = data
        budget = self._cache_budget()
        while len(c) > 6 and (len(c) > self._CACHE_MAX_PHOTOS or c.total() > budget):
            c.pop(next(iter(c)))        # the one not looked at for longest

    def cached_preview(self, photo):
        """The picture kept for `photo` (PNG bytes), or None."""
        c = getattr(self, "_pre_cache", None)
        return c.get(photo.imgid) if c is not None else None

    def drop_cached_preview(self, photo=None):
        c = getattr(self, "_pre_cache", None)
        if c is not None:
            c.pop(photo.imgid, None) if photo is not None else c.clear()

    def _prefetch_order(self, pos, reach):
        """Positions to keep ready, nearest first, the direction of travel (forward) a little ahead of the other."""
        n = self.store.get_n_items()
        order = []
        for d in range(1, reach + 1):
            order.append(pos + d)
            if d <= max(2, reach // 2):
                order.append(pos - d)
        return [j for j in order if 0 <= j < n]

    def prefetch_neighbors(self, photo, size):
        """Render the photos around `photo` at `size` in the background so that moving to one shows it at once, as
        many as memory allows. The engine renders them in a pipeline of its own, so the open photo is not disturbed;
        a kept picture is dropped when its photo is edited. One at a time, and only once the open photo is on screen.
        The pictures are the same lossless renders the editor would ask for itself."""
        self._picture_cache()
        if self._pre_busy:
            return
        pos = self._position(photo)
        if pos is None:
            return
        avg = self._pre_cache.average() or size * size * 2.5
        fits = int(self._cache_budget() // max(avg, 1))
        keep = max(6, min(fits, self._CACHE_MAX_PHOTOS))
        todo = [self.store.get_item(j) for j in self._prefetch_order(pos, keep // 2 + 1)]
        todo = [p for p in todo if p.imgid not in self._pre_cache]       # the window is smaller than `keep`, so this ends
        if not todo:
            return
        target = todo[0]
        edits = self._edit_count
        self._pre_busy = True
        self._pre_keep = keep

        def done(f):
            try:
                res = f.result()
                png = None if res.is_error or res.cancelled else res.image_bytes
            except Exception:
                png = None
            GLib.idle_add(self._prefetched, target, png, edits, photo, size)
        self.engine.call("render", input={"imgid": target.imgid}, width=size, height=size).add_done_callback(done)

    def _prefetched(self, target, png, edits, photo, size):
        self._pre_busy = False
        if png and edits == self._edit_count:           # nothing was edited while it rendered
            self._pre_cache[target.imgid] = png
            keep, budget = getattr(self, "_pre_keep", 6), self._cache_budget()
            over = len(self._pre_cache) > keep or (len(self._pre_cache) > 6 and
                                                   self._pre_cache.total() > budget)
            if over and self.editor is not None:
                where = {self.store.get_item(i).imgid: i for i in range(self.store.get_n_items())}
                here = where.get(self.editor.photo.imgid)
                while over and here is not None:
                    # let the one farthest from the open photo go
                    self._pre_cache.pop(max(self._pre_cache, key=lambda k: abs(where.get(k, 10 ** 9) - here)))
                    over = len(self._pre_cache) > keep or (len(self._pre_cache) > 6 and
                                                           self._pre_cache.total() > budget)
        if self.editor is not None and self.editor.photo is photo:
            self.prefetch_neighbors(photo, size)       # the next one in line
        return GLib.SOURCE_REMOVE

    def photo_edited(self, photo, own=False):
        """An edit was saved: the cached thumbnail is out of date. `own`: the editor saved what it is showing, so the
        picture it kept is still the right one."""
        self._edit_count += 1
        self._last_activity = time.monotonic()
        self.builder.redo(photo.imgid)
        if not own:
            self.drop_cached_preview(photo)
        photo.failed = False
        photo.stale = True      # keep showing the old picture until the new one arrives
        photo.queued = False
        if photo.wanted:
            self.loader.want(photo)
        self.refresh_counts()      # it may have just become edited, or been reset
        return GLib.SOURCE_REMOVE

    def export_photos(self, args, folder):
        """Export in the background, one photo per request: a preview or a list asked for in between is
        answered after the photo being exported, not after the whole batch."""
        ids = list(args["imgids"])
        run = export_run.ExportRun(len(ids), folder)
        self._exports.append(run)
        self._show_exports()

        def work():
            for n, imgid in enumerate(ids, 1):
                if run.over:
                    break
                try:
                    res = self.engine.call("export_images", **dict(args, imgids=[imgid], sequence=n)).result(900)
                    info = res.json if not res.is_error else None
                    if info and info.get("ok"):
                        run.exported()
                    else:
                        run.went_wrong(res.text)
                except (EngineError, ValueError, KeyError) as e:
                    run.went_wrong(str(e))
                GLib.idle_add(self._show_exports)
            GLib.idle_add(self._export_finished, run)
        threading.Thread(target=work, daemon=True).start()

    def _export_bar(self):
        """How far an export is, with a button to stop it, below the photos and the editor alike."""
        self.export_label = Gtk.Label(xalign=0, css_classes=["numeric"])
        self.export_progress = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
        stop = Gtk.Button(label="Stop", tooltip_text="Stop the export. The photos already exported stay.")
        stop.connect("clicked", lambda _b: self._stop_exports())
        bar = Gtk.Box(spacing=12, margin_start=12, margin_end=12, margin_top=6, margin_bottom=6)
        for w in (self.export_label, self.export_progress, stop):
            bar.append(w)
        self.export_bar = Gtk.Revealer(child=bar, transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        return self.export_bar

    def _stop_exports(self):
        for run in self._exports:
            run.cancelled = True
        self.export_label.set_text("Stopping…")

    def _show_exports(self):
        if self._exports and not any(run.cancelled for run in self._exports):
            text, fraction = export_run.progress(self._exports)
            self.export_label.set_text(text)
            self.export_progress.set_fraction(fraction)
        self.export_bar.set_reveal_child(bool(self._exports))
        return GLib.SOURCE_REMOVE

    def _export_finished(self, run):
        self._exports.remove(run)
        self._show_exports()
        GLib.idle_add(self._close_if_done)
        text, any_done = run.summary()
        if any_done:
            t = Adw.Toast(title=text, button_label="Show folder", timeout=10)
            t.connect("button-clicked", lambda _t: Gtk.FileLauncher.new(Gio.File.new_for_path(run.folder)).launch(self, None, None))
            self._show_toast(t)
        else:
            self.toast(text)
        return GLib.SOURCE_REMOVE

    # -- stacks -----------------------------------------------------------
    def toggle_stack(self, photo):
        if photo is None or not photo.stack:
            return
        self._open_stacks ^= {photo.stack}
        self.reload()

    def stack_action(self, how):
        """Stack the picked photos, take their stacks apart, or stack the bursts among them (or among all listed)."""
        picked = self.picked_photos()
        if how == "stack" and len(picked) < 2:
            self.toast("Select two or more photos to stack")
            return
        if how == "unstack" and not any(p.stack for p in picked):
            self.toast("Select a stack to take apart")
            return
        photos = picked if how != "bursts" or len(picked) > 1 else self.selected_photos()
        args = {"imgids": [p.imgid for p in photos]}
        if how == "unstack":
            args["remove"] = True
        elif how == "bursts":
            args["burst_seconds"] = 2
        fut = self.engine.call("stack_images", **args)

        def done(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self.toast, str(e))
                return
            if res.is_error:
                GLib.idle_add(self.toast, res.text)
                return
            if how == "bursts":
                n = res.json["stacks"]
                GLib.idle_add(self.toast, "Made %d stack%s" % (n, "" if n == 1 else "s") if n
                              else "No shots within 2 seconds of each other")
            GLib.idle_add(self.reload)
        fut.add_done_callback(done)

    # -- data -----------------------------------------------------------
    _keep_place = False

    def refresh(self, select_roll=None, keep=False):
        self._keep_place = keep
        """Re-read the sidebar. The engine answers off the main thread, so a slow answer (a busy
        render, a big library) never freezes the window."""
        self._refresh_seq = getattr(self, "_refresh_seq", 0) + 1
        self._edit_count += 1
        seq = self._refresh_seq
        futs = [self.engine.call(name) for name in ("list_film_rolls", "list_images", "list_tags")]

        def work():
            try:
                rolls = futs[0].result(60).json
            except EngineError as e:
                GLib.idle_add(self._error, str(e))
                return
            try:
                self.builder.add([im["imgid"] for im in futs[1].result(60).json])
            except (EngineError, ValueError, TypeError, KeyError):
                pass
            try:
                counts = filters.view_counts(futs[1].result(60).json)
            except EngineError:
                counts = {}
            try:
                tags = [t for t in futs[2].result(30).json
                        if t["count"] > 0 and not t["name"].startswith("Lighthouse|")]   # the flag is a tag; "Flagged" above shows it
            except EngineError:
                tags = []
            GLib.idle_add(self._refreshed, seq, rolls, counts, tags)
        threading.Thread(target=work, daemon=True).start()

    def refresh_counts(self):
        """Bring the quick-filter numbers up to date after a rating, flag or label changed, without rebuilding the
        sidebar (which would drop the roll or filter the user is looking at)."""
        if getattr(self, "_counts_timer", 0):
            return
        def go():
            self._counts_timer = 0
            fut = self.engine.call("list_images")

            def work():
                try:
                    counts = filters.view_counts(fut.result(60).json)
                except EngineError:
                    return
                GLib.idle_add(self._counts_ready, counts)
            threading.Thread(target=work, daemon=True).start()
            return GLib.SOURCE_REMOVE
        self._counts_timer = GLib.timeout_add(400, go)

    def _show_filter_row(self, row, counts):
        """Labels and stars are listed once a photo has them: thirteen rows of zeros are only in the way."""
        n = counts.get(row.view, 0)
        if row.view.startswith("stars:"):
            n -= counts.get("stars:%d" % (int(row.view[6:]) + 1), 0)      # "4 & up" says nothing that "5" does not when all have 5
        row.set_visible(row.view in ("edited", "flagged", "rejected") or n > 0 or row is self.roll_list.get_selected_row())

    def _counts_ready(self, counts):
        row = self.roll_list.get_first_child()
        while row is not None:
            lbl = getattr(row, "count_label", None)
            if lbl is not None:
                lbl.set_text(str(counts.get(row.view, 0)))
                self._show_filter_row(row, counts)
            row = row.get_next_sibling()
        return GLib.SOURCE_REMOVE

    def _refreshed(self, seq, rolls, counts, tags):
        if seq != self._refresh_seq:
            return GLib.SOURCE_REMOVE      # a newer refresh is on its way
        self.rolls = rolls
        here = self.roll_list.get_selected_row() if self._keep_place else None
        place = (here.roll, here.tag, here.view) if here is not None else None
        self.roll_list.remove_all()
        total = sum(r["images"] for r in self.rolls)
        for label, count, roll in [("All Photos", total, None)] + [
                (r["name"], r["images"], r["film_roll"]) for r in self.rolls]:
            row = Adw.ActionRow(title=GLib.markup_escape_text(label), title_lines=2, css_classes=["side-row"])
            row.add_suffix(Gtk.Label(label=str(count), css_classes=["dim-label"]))
            row.roll, row.tag, row.view = roll, None, None
            row.rolldata = next((r for r in self.rolls if r["film_roll"] == roll), None)
            if roll is not None:
                row.set_tooltip_text(row.rolldata["folder"] if row.rolldata else None)
                row.set_margin_start(14 * (row.rolldata or {}).get("depth", 0))     # inside the folder above it
                click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
                click.connect("pressed", lambda g, _n, x, y, row=row: self._roll_menu(row, x, y))
                row.add_controller(click)
            self.roll_list.append(row)
        if counts and total:
            head = Gtk.ListBoxRow(selectable=False, activatable=False, child=Gtk.Label(
                label="Quick filters", xalign=0, css_classes=["heading", "dim-label"],
                margin_top=12, margin_start=12, margin_bottom=4))
            head.roll = head.tag = head.view = None
            head.update_property([Gtk.AccessibleProperty.LABEL], ["Quick filters"])
            self.roll_list.append(head)
            quick = [("Edited", "edited"), ("Flagged", "flagged"), ("Rejected", "rejected")] + [(c.capitalize() + " label", "label:" + c) for c in filters.COLORS] + \
                    [("\u2605" * n + (" & up" if n < 5 else ""), "stars:%d" % n) for n in range(5, 0, -1)]
            for title, view in quick:
                row = Adw.ActionRow(title=GLib.markup_escape_text(title), title_lines=2, css_classes=["side-row"])
                row.count_label = Gtk.Label(label=str(counts.get(view, 0)), css_classes=["dim-label"])
                row.add_suffix(row.count_label)
                row.roll, row.tag, row.view = None, None, view
                if view.startswith("label:"):
                    row.add_prefix(Gtk.Box(css_classes=["label-dot", "label-" + view[6:]], valign=Gtk.Align.CENTER))
                self.roll_list.append(row)
                self._show_filter_row(row, counts)
                if view == (place[2] if place else None):
                    row.set_visible(True)
        if tags:
            head = Gtk.ListBoxRow(selectable=False, activatable=False, child=Gtk.Label(
                label="Collections and keywords", xalign=0, css_classes=["heading", "dim-label"],
                margin_top=12, margin_start=12, margin_bottom=4))
            head.roll = head.tag = head.view = None
            head.update_property([Gtk.AccessibleProperty.LABEL], ["Collections and keywords"])
            self.roll_list.append(head)
            for t in tags:
                row = Adw.ActionRow(title=GLib.markup_escape_text(t["name"].replace("|", " \u203a ")), title_lines=2, css_classes=["side-row"])
                row.add_suffix(Gtk.Label(label=str(t["count"]), css_classes=["dim-label"]))
                row.roll, row.tag, row.view = None, t["name"], None
                click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
                click.connect("pressed", lambda g, _n, x, y, row=row: self._tag_menu(row, x, y))
                row.add_controller(click)
                self.roll_list.append(row)
        row, i = None, 0
        while place is not None and (row := self.roll_list.get_row_at_index(i)) is not None:
            if (getattr(row, "roll", 0), getattr(row, "tag", 0), getattr(row, "view", 0)) == place and row.get_selectable():
                break
            i += 1
        self.roll_list.select_row(row or self.roll_list.get_row_at_index(0))
        if self._watch is None:
            self._watch = relink.FolderWatch(self)
        self._mark_folders()
        self._watch.ask()
        return GLib.SOURCE_REMOVE

    # -- folders that cannot be found, and the names of the sidebar's folders -----------------------------------------
    _relink_asked = False

    _watch = None
    _folder_states = None       # film roll -> "ok", "missing" or "offline", as the engine last said

    def _folders_seen(self, rows):
        """The engine's answer about the folders: mark the sidebar, keep the banner true, and reload what was waiting
        for one that is back."""
        first = self._folder_states is None
        before = self._folder_states or {}
        states = {r["film_roll"]: r["state"] for r in rows}
        self._folder_states = states
        self._missing = {i for i, s in states.items() if s != "ok"}
        self._mark_folders()
        text = relink.summary(rows)
        self.folder_banner.set_title(GLib.markup_escape_text(text))
        self.folder_banner.set_revealed(bool(text))
        if any(before.get(i, "ok") != "ok" and s == "ok" for i, s in states.items()):
            self._folders_back()
        # asked once: about everything that is not there when the project opens (it may be from another computer), and
        # later only about folders moved or deleted, since a share that drops only needs connecting again
        ask = ("missing", "offline") if first else ("missing",)
        gone = [r for r in self.rolls if states.get(r["film_roll"]) in ask]
        if gone and not self._relink_asked:
            self._relink_asked = True
            self.show_relink(gone)

    def _mark_folders(self):
        row = self.roll_list.get_first_child()
        while row is not None:
            rd = getattr(row, "rolldata", None)
            if rd is not None:
                state = (self._folder_states or {}).get(rd["film_roll"], "ok")
                icon = getattr(row, "warning", None)
                if state != "ok" and icon is None:
                    row.warning = icon = Gtk.Image(icon_name="dialog-warning-symbolic")
                    row.add_prefix(icon)
                if icon is not None:
                    icon.set_visible(state != "ok")
                    icon.set_tooltip_text("Disconnected: check the network share or drive" if state == "offline"
                                          else "The photos in this folder cannot be found")
            row = row.get_next_sibling()

    def _folders_back(self):
        self.toast("The photos are available again")
        for i in range(self.store.get_n_items()):
            photo = self.store.get_item(i)
            if photo.failed or photo.texture is None:
                photo.failed = False
                photo.queued = False
                if photo.wanted:
                    self.loader.want(photo)
        if self.editor is not None:
            self.editor.reload_picture()

    def folders_relinked(self):
        self.refresh()
        if self._watch is not None:
            self._watch.ask()

    def show_relink(self, gone=None):
        gone = gone if gone is not None else [r for r in self.rolls if r["film_roll"] in getattr(self, "_missing", set())]
        if not gone:
            self.toast("All the photos are where the project expects them")
            return
        relink.RelinkDialog(self, gone).present(self)

    def _roll_menu(self, row, x, y):
        rd = row.rolldata
        if rd is None:
            return
        pop = Gtk.Popover(has_arrow=False)
        pop.set_parent(row)
        pop.set_pointing_to(Gdk.Rectangle(int(x), int(y), 1, 1))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=4, margin_bottom=4, margin_start=4, margin_end=4)
        items = [("Rename…", lambda: self.rename_roll(rd))]
        if not rd.get("in_project") and rd["film_roll"] not in getattr(self, "_missing", set()):
            items.append(("Delete from disk…", lambda: self.delete_roll(rd)))
        if rd["film_roll"] in getattr(self, "_missing", set()):
            items.append(("Locate the folder…", lambda: self.show_relink([rd])))
        for label, fn in items:
            b = Gtk.Button(label=label, css_classes=["flat"])
            b.connect("clicked", lambda _b, fn=fn: (pop.popdown(), fn()))
            box.append(b)
        pop.set_child(box)
        pop.popup()

    def _tag_menu(self, row, x, y):
        """Rename or delete a keyword or collection from its sidebar row."""
        pop = Gtk.Popover(has_arrow=False)
        pop.set_parent(row)
        pop.set_pointing_to(Gdk.Rectangle(int(x), int(y), 1, 1))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=4, margin_bottom=4, margin_start=4, margin_end=4)
        for label, fn in (("Rename…", self.ask_rename_tag), ("Delete…", self.ask_delete_tag)):
            b = Gtk.Button(label=label, css_classes=["flat"])
            b.connect("clicked", lambda _b, fn=fn: (pop.popdown(), fn(row.tag)))
            box.append(b)
        pop.set_child(box)
        pop.popup()

    def change_tag(self, **args):
        fut = self.engine.call("change_tag", **args)

        def done(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self.toast, str(e))
                return
            if res.is_error:
                GLib.idle_add(self.toast, res.text)
            GLib.idle_add(self.refresh)
            GLib.idle_add(self.reload)
        fut.add_done_callback(done)

    def ask_rename_tag(self, tag):
        # a collection is renamed without the prefix that marks it as one
        prefix = albums.PREFIX if tag.startswith(albums.PREFIX) else ""
        entry = Gtk.Entry(text=tag[len(prefix):], activates_default=True, width_chars=32)
        dlg = Adw.AlertDialog(heading="Rename", body="A name already in use joins the two together.", extra_child=entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("rename", "Rename")
        dlg.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("rename")

        def answered(_d, r):
            new = entry.get_text().strip().strip("|")
            if r == "rename" and new and prefix + new != tag:
                self.change_tag(name=tag, to=prefix + new)
        dlg.connect("response", answered)
        dlg.present(self)

    def ask_delete_tag(self, tag):
        dlg = Adw.AlertDialog(heading="Delete “%s”?" % tag.removeprefix(albums.PREFIX).replace("|", " › "),
                              body="It is taken off every photo, with anything filed under it. The photos stay.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", "Delete")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.connect("response", lambda _d, r: r == "delete" and self.change_tag(name=tag))
        dlg.present(self)

    def rename_roll(self, rd):
        """Give a folder a name: the one the sidebar shows (kept in the project), or with the box ticked the folder's own."""
        folder = os.path.basename(rd["folder"].rstrip("/\\"))
        entry = Gtk.Entry(text=rd["name"], activates_default=True, width_chars=32)
        disk = Gtk.CheckButton(label="Rename the folder on the disk too", visible=not rd.get("in_project"))
        # on the disk it is the folder's own name that is edited, not the longer one the sidebar may show
        disk.connect("toggled", lambda c: entry.set_text(folder if c.get_active() else rd["name"]))
        dlg = Adw.AlertDialog(heading="Rename", body="This is the name the sidebar shows. "
                                                     "Leave it empty to go back to the folder's name (%s)." % folder)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.append(entry)
        box.append(disk)
        dlg.set_extra_child(box)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("rename", "Rename")
        dlg.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("rename")

        def answered(_d, r):
            if r != "rename":
                return
            tool = "rename_folder" if disk.get_active() else "rename_film_roll"
            self._folder_change(self.engine.call(tool, film_roll=rd["film_roll"], name=entry.get_text()))
        dlg.connect("response", answered)
        dlg.present(self)

    def delete_roll(self, rd):
        dlg = Adw.AlertDialog(heading="Delete “%s” from disk?" % rd["name"],
                              body="Its %d photos and their sidecar files go to the trash. Other files in the folder stay, "
                                   "and so do folders inside it." % rd["images"])
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", "Move to Trash")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def answered(_d, r):
            if r != "delete":
                return
            if self._roll == rd["film_roll"]:
                self._roll = None
            self._folder_change(self.engine.call("delete_folder", film_roll=rd["film_roll"]))
        dlg.connect("response", answered)
        dlg.present(self)

    def _folder_change(self, fut):
        """Show the folders and photos as they now are, and say what did not work."""
        def done(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self.toast, str(e))
                return
            if res.is_error:
                GLib.idle_add(self.toast, res.text)
            elif res.json.get("failed"):
                GLib.idle_add(self.toast, "%d could not be moved to the trash: %s"
                              % (len(res.json["failed"]), res.json["failed"][0]["error"]))
            GLib.idle_add(self.refresh)
            GLib.idle_add(self.reload)
        fut.add_done_callback(done)

    def _on_roll_selected(self, _lb, row):
        self.split.set_show_content(True)          # one at a time in a narrow window: now the photos
        if row is None:
            return
        if not hasattr(row, "tag") or (row.roll is None and row.tag is None and not isinstance(row, Adw.ActionRow)):
            return
        self._roll = row.roll
        self._tag = row.tag
        self._view = getattr(row, "view", None)
        self.reload()

    def _engine_changed(self, what, _imgids):
        """The engine says the library changed (called off the main thread); only another process's edit needs a refresh."""
        if "external" in what:
            GLib.idle_add(self._schedule_external_reload)

    def _schedule_external_reload(self):
        if self._external_timer:
            GLib.source_remove(self._external_timer)

        def fire():
            self._external_timer = 0
            self.reload()
            return GLib.SOURCE_REMOVE

        self._external_timer = GLib.timeout_add(400, fire)   # a burst of edits is one refresh
        return GLib.SOURCE_REMOVE

    def reload(self):
        """List the current film roll through the filter, in the chosen order. The engine answers
        off the main thread; only the newest request is shown."""
        self._reload_seq = getattr(self, "_reload_seq", 0) + 1
        seq = self._reload_seq
        fut = self.engine.call("list_images", **filters.apply_view(
            self.filter.query(self._roll, getattr(self, "_tag", None)), getattr(self, "_view", None)))

        def work():
            try:
                images = fut.result(120).json
                if self.filter.sort == "sharp":
                    self._measure_sharpness(seq, images)
            except EngineError as e:
                GLib.idle_add(self._reload_failed, str(e))
                return
            GLib.idle_add(self._reloaded, seq, images)
        threading.Thread(target=work, daemon=True).start()

    def _measure_sharpness(self, seq, images):
        """Add "sharpness" to each image, a few at a time so the engine stays free for thumbnails in between.
        Runs off the main thread; gives up when a newer listing has been asked for."""
        by_id = {im["imgid"]: im for im in images}
        ids = list(by_id)
        for start in range(0, len(ids), 8):
            if seq != self._reload_seq:
                return
            if len(ids) > 40 and start % 40 == 0:
                GLib.idle_add(self.toast, "Measuring sharpness: %d of %d" % (start, len(ids)))
            res = self.engine.call("score_sharpness", imgids=ids[start:start + 8]).result(120)
            if res.is_error:
                raise EngineError(res.text)
            for row in res.json:
                by_id[row["imgid"]]["sharpness"] = row["sharpness"]

    def _reload_failed(self, message):
        if self.stack.get_visible_child_name() == "loading":
            self.stack.set_visible_child_name("empty")
        self._error(message)
        return GLib.SOURCE_REMOVE

    def _reloaded(self, seq, images):
        if seq != self._reload_seq:
            return GLib.SOURCE_REMOVE
        view = getattr(self, "_view", None)
        images = filters.view_images(images, view)
        self._offer_facets(filters.facets(images))
        images = self.filter.order(images)
        total = len(images)
        counts = {}
        if view is None and not self.filter.active:      # a filter is after particular photos: show every match
            images, counts = stacks.collapse(images, self._open_stacks)
        # one splice, not an append each: every append makes the grid lay itself out again, which on a big library
        # is most of the wait
        # thumbnails already seen are shown again at once: after a change of folder or view nothing that was on screen
        # waits to be read a second time. Marked stale, so the loader checks each against the engine behind it
        for i in range(self.store.get_n_items()):
            old = self.store.get_item(i)
            if old.texture is not None:
                self._seen_thumbs[old.imgid] = old.texture
                self._seen_thumbs.move_to_end(old.imgid)
        while len(self._seen_thumbs) > self._SEEN_THUMBS:
            self._seen_thumbs.popitem(last=False)
        # a photo already listed keeps its object: making thousands again, and splicing them in, froze the window on
        # every refresh of a big library
        listed = {}
        for i in range(self.store.get_n_items()):
            old = self.store.get_item(i)
            listed[old.imgid] = old
        photos = []
        for place, im in enumerate(images):
            rating, labels = im.get("rating", 0), im.get("color_labels", [])
            rejected, flagged = bool(im.get("rejected")), bool(im.get("flagged"))
            p = listed.get(im["imgid"])
            if p is None or p.path != im["path"]:
                p = Photo(im["imgid"], im["path"], rating, labels, rejected, flagged)
                p.texture = self._seen_thumbs.get(p.imgid)
            else:
                for name, value in (("rating", rating), ("labels", labels), ("rejected", rejected), ("flagged", flagged),
                                    ("failed", False)):
                    if getattr(p, name) != value:
                        setattr(p, name, value)     # only a change tells the cell to draw again
            p.taken, p.place = im.get("taken", 0), place
            p.version = im.get("version", 0)
            p.stack = im.get("stack", 0)
            if p.stack_count != counts.get(p.imgid, 0):
                p.stack_count = counts.get(p.imgid, 0)
            p.stale = p.texture is not None
            photos.append(p)
        if self.editor is not None:
            photos.sort(key=filters.strip_key)      # the grid is the filmstrip just now
        same = len(photos) == self.store.get_n_items() and all(self.store.get_item(i) is p for i, p in enumerate(photos))
        if same:
            self._schedule_visible()        # the cells stay: have the pictures on screen checked again
        else:
            self.store.splice(0, self.store.get_n_items(), photos)
        n = total                    # photos inside closed stacks count too
        self.count_label.set_text("%d photo%s%s" % (n, "" if n == 1 else "s",
                                                    " (filtered)" if self.filter.active else ""))
        if self.filter.active:
            self.filter_btn.add_css_class("suggested-action")
        else:
            self.filter_btn.remove_css_class("suggested-action")
        self.empty.set_title("No photos match" if self.filter.active else "No photos yet")
        self.empty.set_description("Change or clear the filter." if self.filter.active
                                   else "Import a folder of photos, or drop them here.")
        self.empty_btn.set_visible(not self.filter.active and not (self._view or self._tag))
        self.stack.set_visible_child_name("grid" if n else "empty")
        path, self.resume_path = getattr(self, "resume_path", None), None
        if path:                                    # an engine that stopped was started again: back to the photo that was open
            for i in range(self.store.get_n_items()):
                if self.store.get_item(i).path == path:
                    self.open_editor(self.store.get_item(i))
                    break
        want, self._tablet_wants = self._tablet_wants, None
        if want and not self._open_for_tablet(want):
            self.toast("The tablet's photo is inside a closed stack: open the stack to see it")
        return GLib.SOURCE_REMOVE

    def _build_filter_popover(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12,
                      margin_bottom=12, margin_start=12, margin_end=12)

        def row(title, widget):
            line = Gtk.Box(spacing=12)
            line.append(Gtk.Label(label=title, xalign=0, hexpand=True))
            line.append(widget)
            box.append(line)

        self._saved_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(self._saved_box)
        rating = Gtk.DropDown.new_from_strings(
            ["Any"] + ["%d star%s or more" % (n, "" if n == 1 else "s") for n in range(1, 6)])
        rating.connect("notify::selected", lambda w, _p: self._set_filter(rating=w.get_selected()))
        color = Gtk.DropDown.new_from_strings(["Any"] + [c.capitalize() for c in COLORS])
        color.connect("notify::selected", lambda w, _p: self._set_filter(
            color=None if w.get_selected() == 0 else COLORS[w.get_selected() - 1]))
        rejected = Gtk.Switch(valign=Gtk.Align.CENTER)
        rejected.connect("notify::active", lambda w, _p: self._set_filter(rejected=w.get_active()))
        unrated = Gtk.Switch(valign=Gtk.Align.CENTER)
        unrated.set_tooltip_text("Show only photos with no rating or reject yet; a photo leaves the list once you decide, "
                                 "and the editor moves on to the next one")
        unrated.connect("notify::active", lambda w, _p: self._set_filter(unrated=w.get_active()))
        sort = Gtk.DropDown.new_from_strings([label for _k, label in SORTS])
        sort.connect("notify::selected", lambda w, _p: self._set_filter(
            sort=SORTS[w.get_selected()][0]))
        row("Rating", rating)
        row("Color label", color)
        self._facet_rows = {}
        for field, title in (("camera", "Camera"), ("lens", "Lens"), ("month", "Month taken")):
            drop = Gtk.DropDown.new_from_strings(["Any"])
            drop.update_property([Gtk.AccessibleProperty.LABEL], [title])
            line = Gtk.Box(spacing=12, visible=False)        # shown once there is more than one to choose from
            line.append(Gtk.Label(label=title, xalign=0, hexpand=True))
            line.append(drop)
            box.append(line)
            values = []
            handler = drop.connect("notify::selected", lambda w, _p, f=field, v=values: self._set_filter(
                **{f: v[w.get_selected() - 1] if 0 < w.get_selected() <= len(v) else None}))
            self._facet_rows[field] = (line, drop, values, handler)
        row("Rejected only", rejected)
        row("Cull mode (undecided only)", unrated)
        box.append(Gtk.Separator())
        row("Sort by", sort)
        save = Gtk.Button(label="Save this filter\u2026", halign=Gtk.Align.START,
                          tooltip_text="Keep this filter by name, at the top of this menu; new photos that match appear in it")
        save.add_css_class("flat")
        save.connect("clicked", lambda _b: self.ask_save_filter())
        ends = Gtk.Box(spacing=12)
        ends.append(save)
        box.append(ends)
        self._filter_widgets = {"rating": rating, "color": color, "rejected": rejected, "sort": sort}
        clear = Gtk.Button(label="Clear filter", halign=Gtk.Align.END, hexpand=True)
        clear.add_css_class("flat")

        def reset(_b):
            rating.set_selected(0)
            color.set_selected(0)
            rejected.set_active(False)
            unrated.set_active(False)
            for _line, drop, _values, _handler in self._facet_rows.values():
                drop.set_selected(0)
        clear.connect("clicked", reset)
        self._clear_filter = reset
        ends.append(clear)
        self._filter_popover = Gtk.Popover(child=box)
        self._show_saved_filters()
        return self._filter_popover

    def _show_saved_filters(self):
        """The saved filters, each a button to apply it and one to forget it."""
        while (child := self._saved_box.get_first_child()) is not None:
            self._saved_box.remove(child)
        saved = prefs.get("saved_filters") or []
        if not saved:
            return
        self._saved_box.append(Gtk.Label(label="Saved filters", xalign=0, css_classes=["heading", "dim-label"]))
        for item in saved:
            line = Gtk.Box(spacing=4)
            use = Gtk.Button(label=item["name"], hexpand=True, css_classes=["flat"])
            use.connect("clicked", lambda _b, f=item: self.apply_saved_filter(f["filter"]))
            drop = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat"], tooltip_text="Forget this saved filter")
            drop.update_property([Gtk.AccessibleProperty.LABEL], ["Forget " + item["name"]])
            drop.connect("clicked", lambda _b, n=item["name"]: self.forget_filter(n))
            line.append(use)
            line.append(drop)
            self._saved_box.append(line)
        self._saved_box.append(Gtk.Separator())

    def ask_save_filter(self):
        if not filters.snapshot(self.filter):
            self.toast("Set a filter first, then save it")
            return
        entry = Gtk.Entry(placeholder_text="Name of the filter", activates_default=True)
        dlg = Adw.AlertDialog(heading="Save this filter", body="Using an existing name replaces it.", extra_child=entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("save", "Save")
        dlg.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("save")
        dlg.connect("response", lambda _d, r: r == "save" and self.save_filter(entry.get_text()))
        self._filter_popover.popdown()
        dlg.present(self)

    def save_filter(self, name):
        name = " ".join(name.split())
        if not name:
            return
        kept = [f for f in prefs.get("saved_filters") or [] if f["name"] != name]
        kept.append({"name": name, "filter": filters.snapshot(self.filter)})
        prefs.put("saved_filters", sorted(kept, key=lambda f: f["name"].lower()))
        self._show_saved_filters()
        self.toast("Saved \u201c%s\u201d in the filter menu" % name)

    def forget_filter(self, name):
        prefs.put("saved_filters", [f for f in prefs.get("saved_filters") or [] if f["name"] != name])
        self._show_saved_filters()

    def apply_saved_filter(self, saved):
        """Set the filter to a saved one and have the controls say so."""
        want = filters.restore(saved)
        for key, value in want.items():
            setattr(self.filter, key, value)
        widgets = self._filter_widgets
        widgets["rating"].set_selected(want["rating"])
        widgets["color"].set_selected(COLORS.index(want["color"]) + 1 if want["color"] in COLORS else 0)
        widgets["rejected"].set_active(want["rejected"])
        widgets["sort"].set_selected(next((i for i, (k, _l) in enumerate(SORTS) if k == want["sort"]), 0))
        self.search_entry.set_text(want["text"])
        self._filter_popover.popdown()
        self.reload()

    def _offer_facets(self, found):
        """Put the cameras, lenses and months of the photos at hand in the filter's menus, with how many each has."""
        for field, (line, drop, values, handler) in self._facet_rows.items():
            want = getattr(self.filter, field)
            choices = dict(found[field])
            if want and want not in choices:
                choices[want] = 0            # still the filter in force: it must stay visible to be cleared
            keys = [k for k, _n in found[field]] + ([want] if want and want not in dict(found[field]) else [])
            labels = ["Any"] + ["%s (%d)" % (k, choices[k]) for k in keys]
            model = drop.get_model()
            if [model.get_string(i) for i in range(model.get_n_items())] != labels:
                drop.handler_block(handler)
                values[:] = keys
                drop.set_model(Gtk.StringList.new(labels))
                drop.set_selected(keys.index(want) + 1 if want else 0)
                drop.handler_unblock(handler)
            elif drop.get_selected() != (keys.index(want) + 1 if want in keys else 0):
                drop.handler_block(handler)          # a saved filter set it: the menu follows
                drop.set_selected(keys.index(want) + 1 if want in keys else 0)
                drop.handler_unblock(handler)
            line.set_visible(len(keys) > 1 or bool(want))

    def _set_filter(self, **changes):
        for key, value in changes.items():
            setattr(self.filter, key, value)
        self.reload()

    def _on_import(self, _btn):
        """Ask whether to import a folder of pictures or individual pictures, then show the matching chooser."""
        mode = prefs.get("import_mode", "folder")
        folder = Gtk.CheckButton(label="A folder of pictures (and the folders inside it)", active=mode != "files")
        files = Gtk.CheckButton(label="Individual pictures", group=folder, active=mode == "files")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(folder)
        box.append(files)
        dlg = Adw.AlertDialog(heading="Import photos", body="What do you want to import?")
        dlg.set_extra_child(box)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("choose", "Choose…")
        dlg.set_response_appearance("choose", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("choose")

        def answered(_d, response):
            if response != "choose":
                return
            prefs.put("import_mode", "files" if files.get_active() else "folder")
            if files.get_active():
                self._choose_pictures()
            else:
                chooser = Gtk.FileDialog(title="Import photos from a folder", accept_label="Import", initial_folder=folders.start(prefs.get("import_from")))
                chooser.select_folder(self, None, self._import_chosen)
        dlg.connect("response", answered)
        dlg.present(self)

    def _choose_pictures(self):
        chooser = Gtk.FileDialog(title="Import individual pictures", accept_label="Import", initial_folder=folders.start(prefs.get("import_from")))
        flt = Gtk.FileFilter(name="Pictures")
        for ext in sorted(cards.PICTURE_EXTENSIONS):
            flt.add_suffix(ext[1:])
        every = Gtk.FileFilter(name="All files")
        every.add_pattern("*")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        store.append(every)
        chooser.set_filters(store)
        chooser.set_default_filter(flt)
        chooser.open_multiple(self, None, self._pictures_chosen)

    def _pictures_chosen(self, dlg, result):
        try:
            chosen = dlg.open_multiple_finish(result)
        except GLib.Error:
            return
        paths = [f.get_path() for f in chosen if f.get_path()]
        if paths:
            prefs.put("import_from", os.path.dirname(paths[0]))
            self.import_paths(paths)
        elif chosen:
            self.toast("Those pictures are not in a folder on this computer; copy them to one first")

    def _import_chosen(self, dlg, result):
        try:
            folder = dlg.select_folder_finish(result).get_path()
        except GLib.Error:
            return
        if not folder:
            self.toast("That is not a folder on this computer; copy the photos to one first")
            return
        prefs.put("import_from", os.path.dirname(folder))        # the next shoot is usually beside this one
        self.import_folder(folder)

    # -- Lightroom edits ------------------------------------------------
    def _lr_catalog(self, *_a):
        dlg = Gtk.FileDialog(title="Lightroom catalog (.lrcat)")
        flt = Gtk.FileFilter(name="Lightroom catalogs")
        flt.add_pattern("*.lrcat")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        dlg.set_filters(store)
        dlg.open(self, None, lambda d, r: self._lr_chosen(d, r, False))

    def _lr_folder(self, *_a):
        dlg = Gtk.FileDialog(title="Folder with Lightroom sidecars (.xmp)")
        dlg.select_folder(self, None, lambda d, r: self._lr_chosen(d, r, True))

    def _lr_chosen(self, dlg, result, folder):
        try:
            f = dlg.select_folder_finish(result) if folder else dlg.open_finish(result)
        except GLib.Error:
            return
        path = f.get_path()
        self.toast("Applying Lightroom edits…")
        self.busy_begin()

        def work():
            try:
                source = from_folder(path) if folder else from_catalog(path, None)
                notes = []
                done = apply_lightroom(self.engine, source, out=notes.append)
                msg = "Lightroom edits: %d applied, %d already edited, %d not in the library" % (
                    done["applied"], done["skipped"], done["not in library"])
                if not folder:
                    colls, smart = collections_from_catalog(path, None)
                    got = apply_collections(self.engine, colls, out=notes.append)
                    msg += "; %d collection%s tagged" % (got["collections"], "" if got["collections"] == 1 else "s")
                    if smart:
                        msg += " (%d smart collection%s not copied)" % (len(smart), "" if len(smart) == 1 else "s")
            except Exception as e:  # a bad catalog is the user's to hear about, not a crash
                msg = "Could not read that: %s" % e
            GLib.idle_add(self._lr_done, msg)
        threading.Thread(target=work, daemon=True).start()

    def _lr_done(self, msg):
        self.busy_end()
        self.toast(msg)
        self.refresh()
        return GLib.SOURCE_REMOVE

    def _ingest(self, *_a, source=None):
        from .ingest import IngestDialog
        dlg = IngestDialog(self)
        if source:
            dlg.set_source(source)
        dlg.present(self)

    def card_inserted(self, folder, label, count):
        """A camera card was mounted: offer to import it with the last-used ingest preset (the destination, rename pattern
        and so on come from that preset; the engine copies only files not already in the destination)."""
        from . import cards
        app = self.get_application()
        if app is not None and app.get_active_window() not in (self, None):
            return GLib.SOURCE_REMOVE       # another project's window is in front: it offers the card
        t = Adw.Toast(title=cards.message(label, count), button_label="Import…", timeout=30)
        t.connect("button-clicked", lambda _t: self._ingest(source=folder))
        self.toasts.add_toast(t)
        return GLib.SOURCE_REMOVE

    def ingest_done(self, msg):
        self.toast(msg)
        self.refresh()
        return GLib.SOURCE_REMOVE

    def import_folder(self, folder):
        self._import(folder=folder, recursive=True)

    def import_paths(self, paths):
        """Import just these pictures."""
        self._import(paths=list(paths))

    def _import(self, **args):
        self.count_label.set_text("Importing...")
        self.busy_begin()

        def note(_id, fraction):
            GLib.idle_add(lambda: (self.count_label.set_text("Importing… %d%%" % round(fraction * 100)), False)[-1])
        self.engine.progress["import_images"] = note
        self.engine.call("import_images", **args).add_done_callback(lambda f: GLib.idle_add(self._import_finished, f))

    def _import_finished(self, fut=None):
        self.engine.progress.pop("import_images", None)
        self.busy_end()
        try:
            res = fut.result() if fut is not None else None
            if res is not None:
                self.toast(res.text if res.is_error else import_words(res.json))
        except Exception:   # noqa: BLE001 - the library is refreshed either way
            pass
        self.refresh()
        return GLib.SOURCE_REMOVE

    # -- updates ----------------------------------------------------------
    def check_updates(self, silent=False):
        """Ask GitHub for a newer release; offer it, download it here, swap it in and restart."""
        if not silent:
            self.busy_begin()

        def work():
            try:
                rel, err = updater.check(), None
            except (OSError, ValueError) as e:
                rel, err = None, str(e)
            if not silent:
                GLib.idle_add(self.busy_end)
            GLib.idle_add(self._update_found, rel, err, silent)
        threading.Thread(target=work, daemon=True).start()

    def _update_result(self):
        """After an update: say it worked, or say plainly that it did not and what the installer reported."""
        updater.clear_downloads()
        done = updater.finish_pending()
        if done is None:
            return
        kind, text = done
        if kind == "ok":
            self.toast(text)
        else:
            Adw.AlertDialog(heading="The update did not install", body=text).present(self)

    def _update_found(self, rel, err, silent):
        if err:
            print("update check failed:", err, file=sys.stderr, flush=True)
        if err or rel is None:
            if not silent:
                if err:
                    self._error("Could not reach GitHub: " + err)
                else:
                    self.toast("Lighthouse %s is the newest version." % __version__)
            return
        if silent and getattr(self, "_offered", None) == rel["tag"]:
            return                                   # already shown for this release; the menu entry still works
        self._offered = rel["tag"]
        self._offered_rel = rel
        self.update_btn.add_css_class("suggested-action")
        self.update_btn.set_visible(True)
        self.update_btn.set_label("Update to %s" % ".".join(map(str, rel["version"])))
        self.update_btn.set_tooltip_text("A newer version is available: click to update")
        installed = updater.installed_dir()
        target = installed or updater.target_appimage()
        dlg = Adw.AlertDialog(heading="Lighthouse %s is available" % ".".join(map(str, rel["version"])))
        notes = updater.plain_notes(rel["notes"])
        body = "You have %s. The update is %d MB and is checked against GitHub's checksum before it is installed." % (
            __version__, rel["size"] // 1048576)
        if not target:
            body += ("\n\nThis copy was not started from an AppImage or the installer, so it cannot replace itself. "
                     "Update it the way you installed it.")
        dlg.set_body(body + ("\n\n" + notes if notes else ""))
        dlg.add_response("later", "Later")
        if target:
            dlg.add_response("update", "Update and restart")
            dlg.set_response_appearance("update", Adw.ResponseAppearance.SUGGESTED)
        dlg.connect("response", lambda _d, r: r == "update" and self._download_update(rel, target))
        dlg.present(self)

    def _download_update(self, rel, target):
        bar = Gtk.ProgressBar(show_text=True)
        dlg = Adw.AlertDialog(heading="Downloading the update…", extra_child=bar)
        dlg.add_response("cancel", "Cancel")
        stop = threading.Event()
        dlg.connect("response", lambda *_a: stop.set())
        dlg.present(self)

        def work():
            try:
                installed = updater.installed_dir()
                path = updater.download(rel, os.path.join(installed, "updates") if installed else os.path.dirname(target),
                                        lambda f: GLib.idle_add(bar.set_fraction, f), stop.is_set)
                if not installed:
                    updater.install(path, target)
                GLib.idle_add(self._update_done, dlg, path if installed else target, None)
            except InterruptedError:
                pass
            except Exception as e:      # whatever went wrong is shown, not lost in the thread
                GLib.idle_add(self._update_done, dlg, target, str(e) or type(e).__name__)
        threading.Thread(target=work, daemon=True).start()

    def _update_done(self, dlg, target, err):
        dlg.force_close()
        if err:
            self._error("Could not update: " + err)
            return
        engine_pid = self.engine._proc.pid
        configdir = self.engine.configdir
        self._closing_anyway = True
        self._on_close()
        updater.mark_pending(self._offered_rel)      # the next start says whether it worked
        saving = Adw.AlertDialog(heading="Saving the project…", body="Lighthouse restarts when it is done.")
        saving.present(self)

        def hand_over():
            if updater.installed_dir():
                updater.run_installer(target, [engine_pid])       # here target is the downloaded installer
            updater.restart(target)

        def wait():
            # the engine saving and, for a project on a network share, the catalog going back there: both must be done
            # before this process ends
            Engine.wait_closed(configdir, timeout=None)
            GLib.idle_add(hand_over)
        threading.Thread(target=wait, daemon=True).start()

    def _error(self, message):
        if self._engine_gone and "engine" in message:
            return          # the one dialog about the engine has been shown; each later action would add another
        Adw.AlertDialog(heading="Something went wrong", body=message).present(self)

    def _try_auto_restart(self):
        """The engine stopped: start a new one on the same project and open the photo that was open, with a note saying so.
        Not when it keeps happening (three times in ten minutes), or the same crash would go round for ever: then the
        window shows the error and its details."""
        global _DEATHS
        now = time.monotonic()
        _DEATHS = [t for t in _DEATHS if now - t < 600] + [now]
        app = self.get_application()
        if len(_DEATHS) > 3 or self.project is None or not hasattr(app, "open_project") or os.environ.get("LIGHTHOUSE_NO_AUTO_RESTART"):
            return False
        why = (getattr(self.engine, "death_reason", "") or "").strip().splitlines()
        app.resume = {"path": self.editor.photo.path if self.editor is not None else None,
                      "note": "The engine stopped (%s) and was started again. Your ratings and edits are saved; "
                              "the details are in engine-crash.log in the project's folder." % (
                                  why[0].rstrip(".") if why else "no reason given")}
        self._engine_gone = True
        if self.editor is not None:
            self.editor.engine_gone()
        self._restart_project()
        return True

    def _engine_died(self):
        """The engine stopped on its own (a crash): it is started again at once, or, when that keeps happening, the whole
        window is covered with one error so nothing is edited against an engine that is gone. Ratings and edits made before
        are in the library, which the engine writes as it goes."""
        if self._engine_gone:
            return GLib.SOURCE_REMOVE
        if self._try_auto_restart():
            return GLib.SOURCE_REMOVE
        self._engine_gone = True
        if self.editor is not None:
            self.editor.engine_gone()
        page = Adw.StatusPage(icon_name="dialog-error-symbolic", title="Lighthouse's engine stopped",
                              description="Ratings and edits made before this are saved in your library (an edit "
                                          "from the last second may not be). Restart to carry on.")
        detail = getattr(self.engine, "death_reason", "") or "The engine closed without saying why."
        text = Gtk.Label(label=detail, selectable=True, wrap=True, xalign=0, css_classes=["monospace", "dim-label"],
                         max_width_chars=70)
        more = Gtk.Expander(label="Details", child=Gtk.ScrolledWindow(child=text, max_content_height=180,
                                                                      propagate_natural_height=True,
                                                                      hscrollbar_policy=Gtk.PolicyType.NEVER),
                            halign=Gtk.Align.CENTER)
        restart = Gtk.Button(label="Restart", css_classes=["suggested-action", "pill"], halign=Gtk.Align.CENTER)
        quit_ = Gtk.Button(label="Close", css_classes=["pill"], halign=Gtk.Align.CENTER)
        row = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        row.append(quit_)
        row.append(restart)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, valign=Gtk.Align.CENTER)
        box.append(page)
        box.append(more)
        box.append(row)
        # opaque and over everything, the header bars too; the window's own colors
        cover = Adw.Bin(child=box, css_classes=["background", "engine-error"], hexpand=True, vexpand=True)
        self.crash_layer.add_overlay(cover)
        self.toasts.set_sensitive(False)        # nothing underneath takes a key or a click any more
        restart.connect("clicked", lambda _b: self._restart_project())
        quit_.connect("clicked", lambda _b: self.close())
        restart.grab_focus()
        return GLib.SOURCE_REMOVE

    def _restart_project(self):
        app, project = self.get_application(), self.project
        if project is not None and hasattr(app, "open_project"):
            app.open_project(project)       # first: the app quits when its last window closes
        self.close()

    def close_project(self):
        """Back to the welcome screen: this project's window and engine close, the app stays."""
        # the welcome screen comes once the window has agreed to close
        self._then_welcome = hasattr(self.get_application(), "show_welcome")
        self.close()

    def _working(self):
        """What closing now would cut short, in words, or None."""
        if any(not run.cancelled for run in self._exports):
            return "An export is still running."
        if self._bulk:
            return "Settings are still being applied to photos."
        return None

    def _ask_before_closing(self, what):
        dlg = Adw.AlertDialog(heading="Still working", body=what + " Closing now leaves the rest undone.")
        dlg.add_response("cancel", "Keep open")
        dlg.add_response("now", "Close now")
        dlg.add_response("after", "Close when finished")
        dlg.set_response_appearance("now", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("after")
        dlg.set_close_response("cancel")

        def answer(_d, response):
            self._asking = None
            if response == "now":
                self._closing_anyway = True
                # once the question has gone: a close while it is up only dismisses it
                GLib.idle_add(self.close)
            elif response == "after":
                self._close_when_done = True
                self._close_if_done()
            else:
                self._then_welcome = False
        dlg.connect("response", answer)
        self._asking = dlg
        dlg.present(self)

    def _close_if_done(self):
        if self._close_when_done and not self._working():
            self._close_when_done = False
            if self._asking is not None:
                self._asking.force_close()
                self._asking = None
            GLib.idle_add(self.close)
        return GLib.SOURCE_REMOVE

    def _bulk_done(self):
        self._bulk -= 1
        self._close_if_done()
        return GLib.SOURCE_REMOVE

    def _on_close(self, *_a):
        what = None if self._closing_anyway else self._working()
        if what:
            self._ask_before_closing(what)
            return True
        if self._then_welcome:
            self.get_application().show_welcome()
        if not self.is_fullscreen():
            prefs.put("window", {"w": self.get_width(), "h": self.get_height(), "max": self.is_maximized()})
        if self.editor is not None:
            self.editor.close()
        if self._watch is not None:
            self._watch.stop()
        self.loader.stop()
        self.builder.stop()
        if getattr(self, "_pre_cache", None) is not None:
            self._pre_cache.close()     # a temporary cache: gone with the window
        if self._cards is not None:
            self._cards.stop()
        project = getattr(self, "project", None)
        # a project on a network share is copied back there once the engine has let go of it; not waited for either
        self.engine.close_async(after=(lambda: projects.push(project)) if project is not None and project.remote else None)
        return False


def default_recents():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return projects.Recents(os.path.join(base, "lighthouse", "recent-projects.json"))


STRIP_TILE_PX = 72       # a thumbnail in the editor's filmstrip, until the strip is resized
STRIP_MIN_PX, STRIP_MAX_PX = 44, 220


# what the menu entry offers to open
PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".tif", ".tiff")


class LighthouseApp(Adw.Application):
    """With `configdir` (or `project`) given the library opens at once; otherwise the welcome screen asks."""

    def __init__(self, configdir=None, import_dir=None, project=None, recents=None, files=()):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.configdir = configdir
        self.import_dir = import_dir
        self.project_path = project
        self.import_files = list(files)      # pictures to bring into whichever project is opened
        self.recents = recents or default_recents()
        self.welcome = None
        self.connect("activate", self._on_activate)

    def _on_activate(self, _app):
        Gtk.Window.set_default_icon_name(APP_ID)
        css = Gtk.CssProvider()
        css.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        if self.project_path:
            try:
                self.open_project(projects.load(self.project_path))
            except projects.ProjectError as e:
                self.show_welcome()
                self.welcome.toast.add_toast(Adw.Toast(title=str(e)))
        elif self.configdir:
            self.open_project(projects.Project(None, "Lighthouse", self.configdir))
        else:
            self.show_welcome()
            if self.import_files:
                n = len(self.import_files)
                self.welcome.toast.add_toast(Adw.Toast(title="Open or create a project to import %s" % (
                    "the photo" if n == 1 else "the %d photos" % n), timeout=0))

    def show_welcome(self):
        if self.welcome is not None:
            self.welcome.refresh()
            self.welcome.present()
            return
        legacy = os.path.expanduser("~/.config/lighthouse-native")
        legacy_project = projects.Project(None, "Previous library", legacy) \
            if os.path.isfile(os.path.join(legacy, "library.db")) else None
        self.welcome = WelcomeWindow(self, self.recents, self.open_project, legacy_project, APP_ID)
        self.welcome.connect("close-request", lambda *_a: setattr(self, "welcome", None) or False)
        self.welcome.present()

    def open_project(self, project):
        """Open a project. One on a network share is prepared first (its catalog copied to this computer's disk), which
        takes a while, so that happens in a thread with a window saying so, not with the screen frozen."""
        if not project.remote:
            self._open_ready(project, None)
            return
        host = self.welcome or Adw.ApplicationWindow(application=self, default_width=560, default_height=200)
        spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32)
        label = Gtk.Label(label="Opening %s from the network share…" % project.name, wrap=True)
        detail = Gtk.Label(label="", css_classes=["dim-label"])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=24, margin_bottom=24,
                      margin_start=24, margin_end=24, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        for w in (spinner, label, detail):
            box.append(w)
        dlg = Adw.Dialog(child=box, title="Opening project", can_close=False, content_width=420)
        dlg.present(host)
        result = {}

        def work():
            try:
                # closed a moment ago, it may still be on its way back to the share
                Engine.wait_closed(project.configdir)
                result["note"] = projects.prepare(
                    project, lambda t: GLib.idle_add(lambda: (detail.set_text(t), False)[-1]))
            except projects.ProjectError as e:
                result["error"] = str(e)
            GLib.idle_add(finished)

        def finished():
            dlg.set_can_close(True)
            dlg.force_close()
            if "error" in result:
                host.present()
                err = Adw.AlertDialog(heading="Lighthouse could not open the project", body=result["error"])
                err.add_response("ok", "OK")
                err.present(host)
            else:
                self._open_ready(project, result.get("note"))
            return False
        threading.Thread(target=work, daemon=True).start()

    def _open_ready(self, project, note):
        try:
            engine = Engine(project.configdir)
        except EngineError as e:
            dlg = Adw.AlertDialog(heading="Lighthouse could not start its engine", body=str(e))
            dlg.add_response("ok", "OK")
            # an empty window has no size of its own, and the alert in it was cut off to a few words
            host = self.welcome or Adw.ApplicationWindow(application=self, default_width=560, default_height=360)
            host.present()
            dlg.present(host)
            return
        if project.path:
            self.recents.add(project)
        win = LibraryWindow(self, engine, project)
        win.present()
        resume, self.resume = getattr(self, "resume", None), None
        if resume:
            win.resume_path = resume.get("path")
            win.toast(resume["note"])
        elif note:
            win.toast(note)
        elif project.remote:
            win.toast("This project is on a network share: Lighthouse works on a copy on this computer and updates the share when you close it")
        if self.welcome is not None:
            self.welcome.close()
        engine.call("backup_library", if_older_than_hours=24, keep=10)   # a daily copy of the library database
        companion.autostart(win)
        if self.import_dir:
            win.import_folder(self.import_dir)
            self.import_dir = None
        if getattr(self, "import_files", None):
            win.import_paths(self.import_files)
            self.import_files = []


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="lighthouse-gtk", description="Lighthouse for GNOME")
    ap.add_argument("--configdir", help="open this engine config directory (holds the library) at once, with no welcome screen")
    ap.add_argument("files", nargs="*", metavar="file", help="a .lighthouse project to open, or photos to import into one")
    ap.add_argument("--import-dir", help="import this folder at start")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)
    diag.install()
    # "Open With" in a file manager hands over photos; anything else is meant as a project
    photos = [os.path.abspath(f) for f in args.files if os.path.splitext(f)[1].lower() in PHOTO_TYPES]
    others = [f for f in args.files if os.path.splitext(f)[1].lower() not in PHOTO_TYPES]
    return LighthouseApp(args.configdir, args.import_dir, others[0] if others else None, files=photos).run([sys.argv[0]])

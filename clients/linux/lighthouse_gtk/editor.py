"""Single-image viewer with the develop panels."""
import copy
import io
import math
import os
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, GLib, GObject, Gtk, Pango  # noqa: E402

from . import prefs, screen_color  # noqa: E402
from .split_view import SplitView  # noqa: E402
from .region_view import RegionView, covers, part_in_view, picture_rect  # noqa: E402
from .history_view import HistoryButton  # noqa: E402
from .app_text import info_lines, shot_line, rating_text  # noqa: E402
from .culling import action_for  # noqa: E402
from .denoise_run import is_raw  # noqa: E402
from .cropmath import crop_nudge, ASPECTS, clip_paint, crop_for_aspect, crop_fit  # noqa: E402
from .crop_overlay import CropOverlay  # noqa: E402
gi.require_version("Graphene", "1.0")
from gi.repository import Graphene  # noqa: E402

from .develop import (WB_PRESETS, SECTIONS, hint, is_edited, neutral_values, ops_in_stack,  # noqa: E402
                      stack_for, track_class, values_from_history)
from . import companion, local as local_adj  # noqa: E402
from . import scalekeys  # noqa: E402
from . import wheel  # noqa: E402
from .cropmath import crop_window, shape_of, swap_frame, trimmed_size  # noqa: E402
from .more import transform_menu  # noqa: E402
from . import curve as curve_mod  # noqa: E402
from .curve_panel import CurvePanel  # noqa: E402
from .mask_overlay import MaskOverlay  # noqa: E402
from .local_panel import LocalPanel, title_of as local_title  # noqa: E402
from . import ai_remove  # noqa: E402
from .centered_scale import CenteredScale  # noqa: E402
from .status_line import StatusLine  # noqa: E402
from .subject import SubjectFlow  # noqa: E402
from .tool_strip import ToolButton  # noqa: E402
from .spot_overlay import SpotOverlay  # noqa: E402
from .spot_panel import SpotPanel  # noqa: E402
from . import spots as spots_mod  # noqa: E402
from .engine import EngineError  # noqa: E402
from .preview_store import PreviewStore  # noqa: E402
from .histogram import compute as compute_histogram  # noqa: E402
from . import preset_list  # noqa: E402
from .presets import revert_call  # noqa: E402

_STORE = []


def preview_store():
    """The pictures kept on this computer's disk between sessions (made on first use)."""
    if not _STORE:
        _STORE.append(PreviewStore())
    return _STORE[0]


NO_PREVIEW = "could not show the preview"
WHITE_HINT = "Click something in the photo that should be gray or white"
PREVIEW_SIZE = 1600       # the sharp picture, shown once the slider stops
DRAG_BUDGET_MS = 90        # what one draft preview may cost while dragging
DRAG_SIZE = 640           # while a slider moves: about 3x quicker from the engine
SETTLE_MS = 350
ZOOM_LIMIT = 16.0                 # the most you can zoom in: 1600%
ZOOM_MAX = 8192           # the largest whole picture the engine draws; a part of one has no such limit
COMMIT_DELAY_MS = 1200
UNDO_GROUP_MS = 800       # slider moves closer together than this are one undo step
UNDO_LIMIT = 100
HISTOGRAM_WIDTH = 384     # the picture is shrunk to this before it is counted
CLIP_SHOWN = 0.001        # clip markers light up above this fraction of the pixels


# develop sections that are tools of their own instead of part of the side panel: id -> title
POPOUT_SECTIONS = {"hsl": "Color mixer", "grading": "Color grading"}
CROP_SLIDERS = [s for sec in SECTIONS for g in sec.groups for s in g.sliders if g.title == "Crop" or s.key == "ashift.rotation"]
TOOL_NAMES = {"Tone curve": "Curve", "Color mixer": "Color", "Color grading": "Grading"}


class EditorPage(Gtk.Box):
    def __init__(self, window, photo):
        name = photo.path.rsplit("/", 1)[-1]
        super().__init__(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        self.set_focusable(True)
        self.window = window
        self.engine = window.engine
        self.photo = photo
        self.values = neutral_values()
        self.active_ops = set()      # modules switched on in the image's history
        self._dirty_ops = set()      # modules changed since the last save, for auto sync
        self._loading = True
        self._live_sent = {}
        self._settle_id = 0
        self._seq = 0                # newest preview asked for
        self._shown = 0              # newest preview on screen
        self._commit_id = 0
        self._scales = {}
        self._undo = []              # (slider values, preset tag, masks, spots and curves) before each step, oldest first
        self._extras_base = None     # the masks, spots and curves as they were when the last undo step closed
        self._redo = []
        self._group_id = 0           # while set, further changes join the open undo step
        self._hist = None
        self._hist_seq = 0
        self._dots = {}              # section id -> its "edited" marker
        self._expanders = {}

        header = Adw.HeaderBar(show_back_button=False)      # it has its own way back to the library
        self.status = StatusLine(lambda: self._range_pick is not None or self.wb_btn.get_active())
        export_btn = Gtk.Button(label="Export…", tooltip_text="Export this photo")
        export_btn.connect("clicked", lambda _b: self._export())
        # the bar's own title is the library page's ("Photos", cut to "Pho..."): show the file instead
        header.set_title_widget(Gtk.Label(label=os.path.basename(photo.path), css_classes=["heading"],
                                          ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=22,
                                          tooltip_text=photo.path))
        self.rating_label = Gtk.Label(css_classes=["dim-label"],
                                      tooltip_text="Keys 0-5 rate, X rejects, 6-9 label")
        header.pack_end(self.rating_label)
        self._photo_handlers = [photo.connect("notify::" + n, self._show_rating)
                                for n in ("rating", "rejected")]
        self._show_rating()
        self.undo_btn = Gtk.Button(icon_name="edit-undo-symbolic", sensitive=False,
                                   tooltip_text="Undo (Ctrl+Z)")
        self.redo_btn = Gtk.Button(icon_name="edit-redo-symbolic", sensitive=False,
                                   tooltip_text="Redo (Ctrl+Shift+Z)")
        for btn, label in ((self.undo_btn, "Undo"), (self.redo_btn, "Redo")):
            btn.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self.undo_btn.connect("clicked", lambda _b: self.undo())
        self.redo_btn.connect("clicked", lambda _b: self.redo())
        back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Back to the library (Esc)")
        back.update_property([Gtk.AccessibleProperty.LABEL], ["Back to the library"])
        back.connect("clicked", lambda _b: self.window.close_editor())
        header.pack_start(back)
        header.pack_start(self.undo_btn)
        header.pack_start(self.redo_btn)
        self.history_btn = HistoryButton(self)
        header.pack_start(self.history_btn)
        self._presets = None            # fetched when the popover first opens
        self._trying = None             # the preset under the pointer, whose look is on screen
        self._try_png = None
        self._try_wait = 0
        self._try_busy = False
        self.zoomed = False
        self._own_size = None
        self._view_timer = 0            # a look at whether the part in view is drawn, while panning
        self._before_sharp = False      # the original is being drawn at full size
        self._before_big = (None, 0)    # the original drawn larger than for the window, and its long edge
        self._region_busy = 0           # the request for the part in view that is on its way
        self._whole_timer = 0
        self._whole_from = None         # the edits the whole picture on screen shows
        scalekeys.handler = self.step_photo
        self.zoom = 1.0                 # the zoom now shown, 1.0 = the photo's own pixels
        self.zoom_target = 1.0          # where the smooth zoom is heading
        self._zoom_anchor = None        # (fraction of the photo, pointer x, y) held still while zooming
        self._zoom_tick = 0
        self.img_w = self.img_h = 0
        self.long_edge = 0              # the photo's own long edge, once known
        self._build_presets()
        self.auto_btn = Gtk.Button(label="Auto", tooltip_text="Set the tone sliders to recommended values for this photo (Ctrl+U)")
        self.auto_btn.connect("clicked", lambda _b: self._auto())
        self.bw_btn = Gtk.ToggleButton(label="B&W", tooltip_text="Black and white, and back to color. The Luminance sliders in Color then set how light each color comes out")
        self.bw_btn.update_property([Gtk.AccessibleProperty.LABEL], ["Black and white"])
        self.bw_btn.connect("toggled", lambda b: b.get_active() != self._is_bw() and self.toggle_bw())
        self.wb_btn = Gtk.ToggleButton(icon_name="color-select-symbolic",
                                       tooltip_text="White balance eyedropper (W): click something that should be gray or white")
        self.wb_btn.update_property([Gtk.AccessibleProperty.LABEL], ["White balance eyedropper"])
        self.wb_btn.connect("toggled", self._wb_toggled)
        turn = Gtk.MenuButton(icon_name="object-rotate-right-symbolic", menu_model=transform_menu(),
                              tooltip_text="Rotate and flip")
        turn.update_property([Gtk.AccessibleProperty.LABEL], ["Rotate and flip"])
        self.crop_btn = ToolButton("Crop", "Crop and straighten (C)")
        self.crop_btn.connect("toggled", lambda b: self._set_cropping(b.get_active()))
        more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        more_pop = Gtk.Popover(child=more)

        def in_menu(b):
            b.add_css_class("flat")
            b.connect_after("clicked", lambda _b: more_pop.popdown())
            more.append(b)
        for label, action, tip in (("Previous settings", "win.previous-settings", "Apply the settings of the photo you edited before this one (Ctrl+Alt+V)"),
                                   ("Sync to selection", "win.sync-settings", "Put this photo's settings on the other selected photos (Ctrl+Shift+S)")):
            in_menu(Gtk.Button(label=label, action_name=action, tooltip_text=tip))
        # merge the photos selected in the filmstrip below (Ctrl+click each, or Shift+click a range)
        for label, mode, tip in (("Merge to HDR", "hdr", "Merge the photos selected in the filmstrip into one HDR photo "
                                                "(Ctrl+click each bracketed shot below, then press this)"),
                                 ("Stitch panorama", "panorama", "Stitch the photos selected in the filmstrip into a panorama "
                                                      "(Ctrl+click each one below, in order, then press this)")):
            b = Gtk.Button(label=label, tooltip_text=tip)
            b.connect("clicked", lambda _b, m=mode: self.window.merge_selected(m))
            in_menu(b)
        in_menu(companion.qr_button(window, "QR code for the web sliders"))
        self.more_btn = Gtk.MenuButton(icon_name="view-more-symbolic", popover=more_pop, tooltip_text="More: previous settings, sync, merge")
        self.more_btn.update_property([Gtk.AccessibleProperty.LABEL], ["More actions"])
        self.zoom_btn = Gtk.ToggleButton(label="Fit", tooltip_text="Fit or 100% (Z, or double-click); scroll the wheel, or pinch, to zoom up to 1600%")
        self.zoom_btn.get_child().set_width_chars(5)      # room for "100%": the tools must not wrap when it changes
        self.zoom_btn.connect("toggled", lambda b: self.set_zoom(b.get_active()))
        self._last_png = self._before_png = self._try_png = self._trying = None
        self.before_btn = Gtk.ToggleButton(label="Before", tooltip_text="Show the photo without any edits (backslash key)")
        self.before_btn.connect("toggled", self._on_before)
        self.compare_btn = Gtk.ToggleButton(label="Compare",
                                            tooltip_text="Compare before and after side by side; drag the line (Y)")
        self.compare_btn.update_property([Gtk.AccessibleProperty.LABEL], ["Compare before and after"])
        self.compare_btn.connect("toggled", self._on_compare)
        both = Gtk.Box(css_classes=["linked"])          # one control: what to see of the unedited photo
        both.append(self.before_btn)
        both.append(self.compare_btn)
        self.proof = None           # soft proofing: {"profile": path, "warn": bool} while on
        for w in (both, self.zoom_btn, turn, self._build_proof()):
            header.pack_start(w)
        # not shown: a click on the histogram and J turn it on
        self.clip_btn = Gtk.ToggleButton(label="Clipping", tooltip_text="Paint clipped highlights red and clipped shadows blue (J)")
        self.clip_btn.connect("toggled", self._on_clip)
        panel_btn = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", active=True,
                                     tooltip_text="Show or hide the edit panel")
        panel_btn.update_property([Gtk.AccessibleProperty.LABEL], ["Show or hide the edit panel"])
        header.pack_end(panel_btn)
        header.pack_end(export_btn)
        header.pack_end(self.more_btn)
        self.panel_btn = panel_btn
        self.info_meta = None

        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True,
                                   hexpand=True, vexpand=True)
        self.picture.set_paintable(photo.texture)   # the thumbnail, until the preview arrives
        kept = self.window.cached_preview(photo)
        if kept is not None:                        # a neighbour was rendered ahead of time: show it at once
            try:
                self.picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(kept)))
                self._last_png = kept
                self._update_histogram(kept)
            except GLib.Error:
                pass
        self._interim = 2 if kept is not None else 0     # 0: the grid's small thumbnail; 1: the camera's stored preview; 2: a sharp picture
        if kept is None:
            self._quick_look()
        self.picture.update_property([Gtk.AccessibleProperty.LABEL], [os.path.basename(photo.path)])
        self.picture.add_css_class("viewer-surface")
        # a small badge in the corner, not a wheel over the middle of the photo: the picture stays readable while it
        # loads, and the words say the photo is still coming, so a soft picture is not taken for the real quality
        self.spinner = Gtk.Box(spacing=8, halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=12, margin_end=12,
                               css_classes=["loading-badge"], can_target=False)
        self.spinner.append(Adw.Spinner(width_request=18, height_request=18))
        self.spinner.append(Gtk.Label(label="Loading full quality\u2026"))
        self.spinner.update_property([Gtk.AccessibleProperty.LABEL], ["Loading the photo"])
        self.region_view = RegionView(self.picture)
        layers = Gtk.Overlay(child=self.picture)
        layers.add_overlay(self.region_view)
        self.scroller = Gtk.ScrolledWindow(child=layers, hexpand=True, vexpand=True,
                                           hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           vscrollbar_policy=Gtk.PolicyType.NEVER)
        self._build_zoom_input()
        overlay = Gtk.Overlay(child=self.scroller, css_classes=["viewer-surface"])
        overlay.add_overlay(self.spinner)
        self.info_label = Gtk.Label(css_classes=["slideshow-caption"], halign=Gtk.Align.START, valign=Gtk.Align.START,
                                    margin_top=12, margin_start=12, xalign=0, visible=False, can_target=False)
        overlay.add_overlay(self.info_label)
        self.cropping = False
        self.crop_aspect = None            # width over height of the photo's pixels to keep; None is free
        self.crop_aspect_name = "Free"
        self._upright = None               # whether the whole photo, turned the right way up, is wider than tall
        self._syncing = False
        self.crop_view = CropOverlay(self.picture, lambda: self.cropping, self._crop_get, self._crop_set, self._crop_shape,
                                     self._checkpoint, self._crop_released, self._over_crop_bar)
        self.crop_view.window = self._crop_window
        self._overlay_box = overlay
        # on the container, so that it works with the crop, mask or spot tool lying over the photo
        middle = Gtk.GestureClick(button=Gdk.BUTTON_MIDDLE, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        middle.connect("pressed", lambda g, *_a: (g.set_state(Gtk.EventSequenceState.CLAIMED),
                                                  self.window.cull([self.photo], ("flag",))))
        overlay.add_controller(middle)
        pick = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pick.connect("pressed", self._wb_click)
        overlay.add_controller(pick)
        self.split_view = SplitView(self.picture)
        overlay.add_overlay(self.split_view)
        for adj in (self.scroller.get_hadjustment(), self.scroller.get_vadjustment()):
            adj.connect("value-changed", lambda *_a: self.split_view.queue_draw())
            adj.connect("value-changed", lambda *_a: self._view_moved())
        overlay.add_overlay(self.crop_view)
        overlay.add_controller(self.crop_view.gesture)
        self.mask_view = MaskOverlay(self.picture, self.local_panel_adjustment, self._mask_moved, self._mask_released,
                                     self._brush_resized)
        self._mattes = {}
        self.mask_view.matte = self._matte_picture
        self._range_pick = None
        overlay.add_overlay(self.mask_view)
        overlay.add_controller(self.mask_view.gesture)
        overlay.add_controller(self.mask_view.motion)
        for adj in (self.scroller.get_hadjustment(), self.scroller.get_vadjustment()):
            adj.connect("value-changed", lambda *_a: self.mask_view.queue_draw())   # the mask moves with a panned photo
            adj.connect("value-changed", lambda *_a: self.spot_view.queue_draw())
        self.spot_view = SpotOverlay(self.picture, self._spot_panel, self._spots_changed)
        overlay.add_overlay(self.spot_view)
        overlay.add_controller(self.spot_view.gesture)
        overlay.add_overlay(self.status)

        split = Adw.OverlaySplitView(sidebar_position=Gtk.PackType.END,
                                     max_sidebar_width=340, min_sidebar_width=280,
                                     sidebar_width_fraction=0.28)
        split.set_content(overlay)
        # the side panel is the edit sliders; with Masking open it is the masks instead, so the sliders do not distract
        self.side = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.side.add_named(self._build_panel(), "edit")
        self.side.add_named(self._build_mask_side(), "mask")
        # a click gesture hears nothing of a drag, which the slider takes for itself
        done = Gtk.EventControllerLegacy(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        done.connect("event", self._side_event)
        self.side.add_controller(done)
        # a panel that comes up would give the keyboard to its first button, which is "Reset all"
        self.side.connect("notify::visible-child-name", lambda *_a: (self.set_focusable(True), self.grab_focus()))
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)       # the histogram stays in view, whatever the tool
        column.append(self._build_histogram())
        strip = Gtk.Box(homogeneous=True, spacing=2, margin_start=12, margin_end=12, margin_top=4, margin_bottom=6)
        column.append(strip)
        column.append(Gtk.Separator())
        self.side.set_vexpand(True)
        column.append(self.side)
        split.set_sidebar(column)
        self._tool_buttons(strip)
        panel_btn.bind_property("active", split, "show-sidebar",
                                GObject.BindingFlags.BIDIRECTIONAL)
        view = Adw.ToolbarView(content=split)
        view.add_top_bar(header)
        view.add_top_bar(self._build_crop_bar())
        view.add_bottom_bar(self._build_amount_bar())
        view.set_vexpand(True)
        self.append(view)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)

        # a photo made by a merge has its settings behind a button, to change and make the merge again
        self.merge_btn = Gtk.Button(label="Merge settings\u2026", visible=False,
                                    tooltip_text="Change the settings this photo was merged with and make the merge again")
        self.merge_btn.connect("clicked", lambda _b: self.window.edit_merge(self.photo))
        header.pack_end(self.merge_btn)

        def merge_known(f):
            try:
                if not f.result().is_error:
                    GLib.idle_add(self.merge_btn.set_visible, True)
            except Exception:
                pass
        self.engine.call("get_merge", imgid=photo.imgid).add_done_callback(merge_known)
        self.engine.call("get_history", imgid=photo.imgid).add_done_callback(
            lambda f: GLib.idle_add(self._history_loaded, f))
        self.engine.call("get_metadata", imgid=photo.imgid).add_done_callback(
            lambda f: GLib.idle_add(self._info_loaded, f))

    # -- panel ----------------------------------------------------------
    def _build_histogram(self):
        self.hist_area = Gtk.DrawingArea(content_height=96, hexpand=True, css_classes=["card"],
                                         margin_top=12, margin_start=16, margin_end=16, margin_bottom=4)
        self.hist_area.set_draw_func(self._draw_histogram)
        self.hist_area.update_property([Gtk.AccessibleProperty.LABEL], ["Histogram of the photo"])
        self.hist_area.set_cursor_from_name("pointer")
        hist_click = Gtk.GestureClick()
        hist_click.connect("released", lambda *_a: self.clip_btn.set_active(not self.clip_btn.get_active()))
        self.hist_area.add_controller(hist_click)
        return self.hist_area

    def _build_panel(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=4,
                      margin_bottom=18, margin_start=16, margin_end=16)
        self.reset_btn = Gtk.Button(label="Reset all", tooltip_text="Put every setting of this photo back to its default (can be undone)",
                                    css_classes=["flat"])
        self.reset_btn.connect("clicked", lambda _b: self.reset_photo())
        self.shot_label = Gtk.Label(css_classes=["caption", "dim-label", "numeric"], xalign=0, hexpand=True, wrap=True,
                                    tooltip_text="Shutter speed, aperture, focal length and ISO")
        line = Gtk.Box(spacing=8)
        line.append(self.shot_label)
        line.append(self.reset_btn)
        box.append(line)
        quick = Gtk.Box(spacing=6, homogeneous=True, margin_bottom=6)      # what changes the whole photo in one click
        for w in (self.auto_btn, self.bw_btn, self.preset_btn):
            quick.append(w)
        box.append(quick)
        # these tools open in the place of this panel, instead of crowding it
        self._tools = []        # (title, widget)
        for sec in SECTIONS:
            if sec.id in POPOUT_SECTIONS:
                self._tools.append((POPOUT_SECTIONS[sec.id], self._section(sec, expander=False)))
            else:
                box.append(self._section(sec))
        self.curve_panel = CurvePanel(self._curve_changed)
        self.subject = SubjectFlow(self)
        self.local_panel = LocalPanel(self._local_changed, self._mask_selected, self.subject.start)
        self.local_panel.pick_color = self._pick_color
        self.local_panel.on_adjusting = lambda: self.mask_view.peek(lambda: self.local_panel.held)
        self.spot_panel = SpotPanel(self._spots_changed, self._spot_tool_toggled, self.set_removing, self._fix_eye)
        self.spot_panel.on_size = self._removal_size
        self.spot_panel.on_find = self._find_dust
        self.spot_panel.on_dust = lambda: self.photo is not None and self._request_preview()
        self.local_panel.on_added = lambda: (self.stop_picking(), self.mask_btn.set_active(True))
        self.connect("unmap", lambda _w: self.stop_picking())
        self._tools = [("Tone curve", self.curve_panel), ("Heal", self.spot_panel)] + self._tools
        panel = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER)
        return panel

    def _tool_side(self, title, widget, cancel=None):
        """A tool's page, in the place of the edit sliders while the tool is open."""
        head = Gtk.Box(spacing=8, margin_top=10, margin_bottom=2, margin_start=16, margin_end=16)
        head.append(Gtk.Label(label=title, css_classes=["title-4"], xalign=0, hexpand=True))
        if cancel:
            head.append(cancel)
        done = Gtk.Button(label="Done", css_classes=["suggested-action"], tooltip_text="Go back to the edit sliders (Esc)")
        done.connect("clicked", lambda _b: self.close_tool())
        head.append(done)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(head)
        widget.set_margin_start(16)
        widget.set_margin_end(16)
        box.append(Gtk.ScrolledWindow(child=widget, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        return box

    def _build_mask_side(self):
        """The Masking panel, which can also go back to how things were."""
        cancel = Gtk.Button(label="Cancel", tooltip_text="Throw away the mask changes made since Masks was opened")
        cancel.connect("clicked", lambda _b: self._cancel_masking())
        return self._tool_side("Masks", self.local_panel, cancel)

    def _cancel_masking(self):
        """Back to the masks as they were when Masking was opened, undo steps taken since included."""
        start = getattr(self, "_mask_start", None)
        if start is not None:
            extras, n_undo = start
            if self._group_id:
                GLib.source_remove(self._group_id)
                self._group_id = 0
            del self._undo[n_undo:]
            self._redo.clear()
            self._restore_extras(extras)
            self._extras_base = self._extras()
            self._sync_undo()
            self._request_preview(self._draft_size())
            self._schedule_settle()
            self._schedule_commit()
        self.mask_btn.set_active(False)

    def _masking_toggled(self, btn):
        on = btn.get_active()
        self.stop_picking()
        if on:
            self._end_compare()
        if on and not self.masking:
            self._mask_start = (self._extras(), len(self._undo))      # what Cancel goes back to
        self.masking = on
        self._mattes = {}                       # the crop may have changed since they were drawn
        self.side.set_visible_child_name("mask" if on else "edit")
        if on:
            self.panel_btn.set_active(True)
            self._only_tool(btn)
            self.side.set_visible_child_name("mask")       # closing another tool put the sliders back
        self.mask_view.queue_draw()
        self._send_state()

    def _side_event(self, ctl, _event):
        event = ctl.get_current_event()
        if event is not None and event.get_event_type() == Gdk.EventType.BUTTON_RELEASE:
            GLib.idle_add(self._release_focus)
        return False

    def _release_focus(self):
        """A slider keeps the focus after a drag, which would take the arrow keys from picture navigation."""
        root = self.get_root()
        if root is not None and isinstance(root.get_focus(), Gtk.Scale):
            self.set_focusable(True)
            self.grab_focus()
        return GLib.SOURCE_REMOVE

    def _tool_buttons(self, strip):
        """A button per tool. Its panel takes the place of the edit sliders, so nothing covers the photo."""
        self.masking = False
        self.mask_btn = ToolButton("Masks", "Masks")
        self.mask_btn.connect("toggled", self._masking_toggled)
        self.tool_btns = {}               # title -> button; one is down at a time, Masks and Crop included
        for title, widget in self._tools:
            self.side.add_named(self._tool_side(title, widget), title)
            btn = ToolButton(TOOL_NAMES.get(title, title), title)
            btn.connect("toggled", self._tool_toggled, title)
            self.tool_btns[title] = btn
        for btn in (self.crop_btn, self.tool_btns["Heal"], self.mask_btn, self.tool_btns["Tone curve"],
                    self.tool_btns["Color mixer"], self.tool_btns["Color grading"]):
            strip.append(btn)

    def stop_picking(self):
        """Forget a click on the photo that a button asked for: another tool, another mask or Esc calls it off."""
        was = self.subject.cancel()
        if self._range_pick is not None:
            self._range_pick, was = None, True
            self.picture.set_cursor_from_name(None)
            self.status.set_text("")
        return was

    def _tool_toggled(self, btn, title):
        self.stop_picking()
        if btn.get_active():
            self._only_tool(btn)
            self.panel_btn.set_active(True)
            self.side.set_visible_child_name(title)
        elif self.side.get_visible_child_name() == title:
            self.side.set_visible_child_name("edit")
        self.spot_view.queue_draw()
        if title == "Heal":
            if not btn.get_active():
                self.spot_panel.paint.set_active(False)
            self.spot_panel.place.set_active(btn.get_active())      # opened to place spots: ready for the first click

    def _only_tool(self, btn):
        """Put the other tools away."""
        for other in [self.mask_btn, self.crop_btn] + list(self.tool_btns.values()):
            if other is not btn:
                other.set_active(False)

    def close_tool(self):
        """Back to the edit sliders. True when a tool was open."""
        was = self.side.get_visible_child_name() != "edit"
        self._only_tool(None)
        return was

    def _section(self, sec, expander=True):
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8,
                        margin_bottom=10)
        if sec.id == "hsl":
            self._mixer_rows = {}
            inner.append(self._mixer_picker())
        for group in sec.groups:
            if group.title:
                inner.append(Gtk.Label(label=group.title, xalign=0,
                                       css_classes=["heading", "dim-label"]))
            if group.title == "White balance":
                line = Gtk.Box(spacing=6)
                line.append(self._wb_presets())
                line.append(self.wb_btn)
                inner.append(line)
            if group.title == "Noise reduction" and is_raw(self.photo.path):
                ai = Gtk.Button(label="AI Denoise…", halign=Gtk.Align.START, action_name="win.ai-denoise",
                                tooltip_text="Make a clean copy of a grainy photo. Best for photos taken in low light")
                inner.append(ai)
            for s in group.sliders:
                # the grading groups repeat "Hue" and "Amount": heard, each has to say which it is
                row = self._slider_row(s, said="%s %s" % (group.title, s.label.lower()) if sec.id == "grading" else None)
                inner.append(row)
                if sec.id == "hsl":
                    self._mixer_rows.setdefault(s.label, []).append(row)
        dot = Gtk.Label(label="\u25cf", css_classes=["accent"], visible=False,
                        tooltip_text="This section has edits")
        dot.update_property([Gtk.AccessibleProperty.LABEL], ["This section has edits"])
        self._dots[sec.id] = dot
        head = Gtk.Box(spacing=8, margin_start=8)
        head.append(Gtk.Image(icon_name=sec.icon))
        head.append(Gtk.Label(label=sec.title, css_classes=["title-4"]))
        head.append(dot)
        reset = Gtk.Button(icon_name="edit-undo-symbolic", css_classes=["flat", "circular"],
                           tooltip_text="Put every %s setting back to its default" % sec.title)
        reset.update_property([Gtk.AccessibleProperty.LABEL], ["Reset " + sec.title])
        reset.connect("clicked", lambda _b: self.reset_section(sec))
        head.append(reset)
        if not expander:
            return inner
        box = Gtk.Expander(label_widget=head, child=inner, expanded=(sec.id == "basic"))
        # or its name for a screen reader is every word of the header and the section
        box.update_property([Gtk.AccessibleProperty.LABEL], [sec.title])
        self._expanders[sec.id] = box
        box.set_visible(sec.id not in prefs.get("hidden_sections", []))
        box.connect("notify::expanded", self._solo)
        menu = Gtk.GestureClick(button=3)
        menu.connect("pressed", lambda _g, _n, x, y: self._section_menu(sec, head, x, y))
        head.add_controller(menu)
        head.set_tooltip_text("Right-click to show fewer sections")
        return box

    def _solo(self, opened, *_a):
        """With one section at a time, opening one closes the others."""
        if opened.get_expanded() and prefs.get("solo_sections", False):
            for other in self._expanders.values():
                if other is not opened:
                    other.set_expanded(False)

    def _section_menu(self, sec, head, x, y):
        pop = Gtk.Popover(has_arrow=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        solo = Gtk.CheckButton(label="One section at a time", active=prefs.get("solo_sections", False))
        solo.connect("toggled", lambda b: self.set_solo(b.get_active(), sec.id))
        box.append(solo)
        hide = Gtk.Button(label="Hide %s" % sec.title, css_classes=["flat"])
        hide.connect("clicked", lambda _b: (pop.popdown(), self.hide_section(sec.id)))
        box.append(hide)
        if prefs.get("hidden_sections", []):
            back = Gtk.Button(label="Show hidden sections", css_classes=["flat"])
            back.connect("clicked", lambda _b: (pop.popdown(), self.show_sections()))
            box.append(back)
        pop.set_child(box)
        pop.set_parent(head)
        pop.set_pointing_to(Gdk.Rectangle(x, y, 1, 1))
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()

    def set_solo(self, on, keep=None):
        prefs.put("solo_sections", on)
        if on and keep in self._expanders:
            for key, other in self._expanders.items():
                other.set_expanded(key == keep)

    def hide_section(self, key):
        hidden = [k for k in prefs.get("hidden_sections", []) if k != key] + [key]
        prefs.put("hidden_sections", hidden)
        self._expanders[key].set_visible(False)
        self.status.set_text("Hidden. Right-click another section to show it again")

    def show_sections(self):
        prefs.put("hidden_sections", [])
        for other in self._expanders.values():
            other.set_visible(True)

    def _mixer_picker(self):
        """Click a color on the photo to be shown only that color's sliders."""
        line = Gtk.Box(spacing=8)
        pick = Gtk.Button(label="Pick a color on the photo", tooltip_text="Shows only the sliders of the color you click")
        every = Gtk.Button(label="All colors", css_classes=["flat"], visible=False)

        def show(name):
            for color, rows in self._mixer_rows.items():
                for row in rows:
                    row.set_visible(name is None or color == name)
            every.set_visible(name is not None)

        def picked(r, g, b):
            name = local_adj.mixer_color(r, g, b)
            if name is None:
                self.status.set_text("That spot is gray; click something with color")
            show(name)
        pick.connect("clicked", lambda _b: self._pick_color(picked))
        every.connect("clicked", lambda _b: show(None))
        line.append(pick)
        line.append(every)
        return line

    def reset_section(self, sec):
        """One section's sliders back to their defaults, as one undo step."""
        if self._loading:
            return
        self._checkpoint()
        for s in sec.sliders:
            self._scales[s.key][0].set_value(s.neutral)

    def _slider_row(self, s, said=None):
        said = said or s.label
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        head = Gtk.Box()
        name = Gtk.Label(label=s.label, xalign=0, hexpand=True)
        value = Gtk.Label(label=s.show(s.neutral), xalign=1, css_classes=["dim-label", "numeric"])
        head.append(name)
        head.append(value)
        # each control has its own reset; dim and inert while there is nothing to reset, so rows do not shift
        reset = Gtk.Button(icon_name="edit-undo-symbolic", css_classes=["flat", "circular", "mini"], opacity=0.0, sensitive=False,
                           valign=Gtk.Align.CENTER, margin_start=4,
                           tooltip_text="Reset %s to %s" % (s.label, s.show(s.neutral)))
        reset.update_property([Gtk.AccessibleProperty.LABEL], ["Reset " + said])
        head.append(reset)
        adj = Gtk.Adjustment(value=s.neutral, lower=s.lo, upper=s.hi, step_increment=s.step,
                             page_increment=s.step * 10)
        look = {"orientation": Gtk.Orientation.HORIZONTAL, "adjustment": adj, "draw_value": False, "hexpand": True, "css_classes": ["slim"]}
        plain = s.neutral == s.lo or track_class(s.key)      # one about color shows the colors instead of a bar
        scale = Gtk.Scale(has_origin=s.neutral == s.lo, **look) if plain else CenteredScale(s.neutral, **look)
        if track_class(s.key):
            scale.add_css_class(track_class(s.key))
        if s.key != "ashift.rotation":       # GTK pulls a drag onto a mark, and Angle must go anywhere
            scale.add_mark(s.neutral, Gtk.PositionType.BOTTOM, None)
        scale.update_property([Gtk.AccessibleProperty.LABEL], [said])
        scalekeys.attach(scale)
        if s.key == "ashift.rotation":
            wheel.turns(scale)
        else:
            wheel.ignore(scale)
        scale.connect("value-changed", self._on_slider, s, value, reset)
        reset.connect("clicked", lambda _b, sc=scale, s=s: self._reset_slider(sc, s))
        scale.set_tooltip_text(hint(s))
        click = Gtk.GestureClick()
        click.connect("pressed", self._on_label_click, scale, s)
        name.add_controller(click)
        name.set_tooltip_text(hint(s))
        row.append(head)
        row.append(scale)
        self._scales[s.key] = (scale, value, s)
        return row

    def _on_label_click(self, gesture, n_press, _x, _y, scale, s):
        if n_press == 2:
            self._reset_slider(scale, s)

    def _reset_slider(self, scale, s):
        scale.set_value(s.neutral)

    # -- zoom -----------------------------------------------------------
    def _build_zoom_input(self):
        click = Gtk.GestureClick()
        click.connect("pressed", self._double_click)
        self.scroller.add_controller(click)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._pan_begin)
        drag.connect("drag-update", self._pan_update)
        self.scroller.add_controller(drag)
        self._pan_from = (0, 0)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                          propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._wheel)
        self.scroller.add_controller(wheel)
        # a touchpad pinch zooms about its center; the photo point under the fingers stays put
        pinch = Gtk.GestureZoom(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pinch.connect("begin", lambda *_a: setattr(self, "_pinch_last", 1.0))
        pinch.connect("scale-changed", self._pinched)
        self.scroller.add_controller(pinch)
        self._pinch_last = 1.0
        move = Gtk.EventControllerMotion()
        move.connect("motion", lambda _c, x, y: setattr(self, "_pointer", (x, y)))
        self.scroller.add_controller(move)
        self._pointer = None

    def _pan_begin(self, *_a):
        self._pan_from = (self.scroller.get_hadjustment().get_value(),
                          self.scroller.get_vadjustment().get_value())

    def _pan_update(self, _g, dx, dy):
        if self.zoomed:
            self.scroller.get_hadjustment().set_value(self._pan_from[0] - dx)
            self.scroller.get_vadjustment().set_value(self._pan_from[1] - dy)

    # -- smooth zoom ----------------------------------------------------
    def _photo_size(self):
        """The photo as shown, in pixels. The shape comes from the picture on screen: it is turned upright and cropped,
        which the sensor's own width and height are not (a portrait shot is a landscape frame with an orientation
        flag, and sizing from the frame stretched it). The size comes from the photo's own pixels."""
        pt = self.picture.get_paintable()
        pw, ph = (pt.get_intrinsic_width(), pt.get_intrinsic_height()) if pt else (0, 0)
        own = self._own_size            # what the engine says it has at 100%, turned, cropped and straightened
        if own and pw and ph and abs(own[0] / own[1] - pw / ph) < 0.02 * pw / ph:
            return own
        if not (pw and ph):
            return (self.img_w or 1, self.img_h or 1)
        if not (self.img_w and self.img_h):
            return pw, ph
        long_edge = max(self.img_w, self.img_h)
        if pw >= ph:
            return long_edge, max(1, round(long_edge * ph / pw))
        return max(1, round(long_edge * pw / ph)), long_edge

    def fit_zoom(self):
        w, h = self._photo_size()
        vw, vh = self.scroller.get_width(), self.scroller.get_height()
        return min(vw / w, vh / h) if vw > 0 and vh > 0 else 1.0

    def _wheel(self, ctl, _dx, dy):
        # the scroll wheel zooms about the pointer (as in Lightroom); Shift and the wheel pans the zoomed photo, and
        # dragging pans it too. A touchpad pinch also arrives as Ctrl and a scroll on some systems
        mods = ctl.get_current_event_state()
        # painting a mask: the wheel is the brush (size; Shift feather) and Ctrl+wheel zooms, as in Lightroom
        if (self.masking or self._removing is not None) and not mods & Gdk.ModifierType.CONTROL_MASK and self.mask_view.resize_brush(
                -dy, feather=bool(mods & Gdk.ModifierType.SHIFT_MASK)):
            return True
        if mods & Gdk.ModifierType.SHIFT_MASK:
            return False
        self.zoom_by(-dy, *(self._pointer or (self.scroller.get_width() / 2, self.scroller.get_height() / 2)))
        return True

    def _pinched(self, gesture, scale):
        import math
        step = math.log(scale / self._pinch_last) / math.log(1.25) if self._pinch_last > 0 and scale > 0 else 0
        self._pinch_last = scale
        ok, cx, cy = gesture.get_bounding_box_center()
        self.zoom_by(step, cx, cy) if ok else self.zoom_by(step)

    def zoom_by(self, steps, px=None, py=None):
        """Zoom by `steps` wheel notches (1.25x each), holding the photo point under (px, py) still."""
        if px is None:
            px, py = self.scroller.get_width() / 2, self.scroller.get_height() / 2
        fit = self.fit_zoom()
        if not self.zoomed:
            if steps <= 0:
                return
            self.zoom = fit
            self.zoom_target = fit
            self._anchor_at(px, py)
            self.set_zoom(True, animate=False)
        elif self._zoom_anchor is None or self._pointer_moved(px, py):
            self._anchor_at(px, py)
        target = min(max(self.zoom_target * 1.25 ** steps, fit * 0.5), ZOOM_LIMIT)
        self.zoom_target = target
        # reaching the fit size ends the zoom. Remembered as a goal, not a number: the fit size itself moves a little
        # while zoomed (scroll bars take room from the view), and a number taken before that would never be reached
        self._to_fit = steps < 0 and target <= fit * 1.001
        if self._to_fit:
            self.zoom_target = fit
        self._start_zoom_animation()

    def _pointer_moved(self, px, py):
        a = self._zoom_anchor
        return a is None or abs(a[1] - px) > 2 or abs(a[2] - py) > 2

    def _anchor_at(self, px, py):
        """Remember which fraction of the photo is under the pointer."""
        pw, ph = self._photo_size()
        cw, ch = pw * self.zoom, ph * self.zoom
        vw, vh = self.scroller.get_width(), self.scroller.get_height()
        ha, va = self.scroller.get_hadjustment(), self.scroller.get_vadjustment()
        ox, oy = max(0.0, (vw - cw) / 2), max(0.0, (vh - ch) / 2)
        fx = min(max((ha.get_value() + px - ox) / cw, 0.0), 1.0)
        fy = min(max((va.get_value() + py - oy) / ch, 0.0), 1.0)
        self._zoom_anchor = (fx, fy, px, py)

    def _start_zoom_animation(self):
        if not self._zoom_tick:
            self._zoom_tick = self.scroller.add_tick_callback(self._zoom_frame)
            self._zoom_last = None

    def _zoom_frame(self, widget, clock):
        now = clock.get_frame_time()
        dt = 1 / 60 if self._zoom_last is None else min((now - self._zoom_last) / 1e6, 0.1)
        self._zoom_last = now
        if getattr(self, "_to_fit", False):
            self.zoom_target = self.fit_zoom()
        gap = self.zoom_target - self.zoom
        # ease out: cover most of the distance quickly, settle softly, whatever the frame rate
        k = 1 - 0.5 ** (dt / 0.045)
        self.zoom = self.zoom_target if abs(gap) < 0.0005 * self.zoom_target else self.zoom + gap * k
        self._apply_zoom()
        if self.zoom == self.zoom_target:
            self._zoom_tick = 0
            self._view_moved()
            if (getattr(self, "_to_fit", False) or self.zoom_target <= self.fit_zoom() * 1.001) and self.zoomed:
                self.set_zoom(False)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _apply_zoom(self):
        """Size the picture for `self.zoom` and keep the anchored point under the pointer."""
        if not self.zoomed:
            return
        pw, ph = self._photo_size()
        cw, ch = max(1, round(pw * self.zoom)), max(1, round(ph * self.zoom))
        self.picture.set_size_request(cw, ch)
        a = self._zoom_anchor
        vw, vh = self.scroller.get_width(), self.scroller.get_height()
        ha, va = self.scroller.get_hadjustment(), self.scroller.get_vadjustment()
        if a is not None:
            fx, fy, px, py = a[0], a[1], a[2], a[3]
            for adj, frac, pos, content, view in ((ha, fx, px, cw, vw), (va, fy, py, ch, vh)):
                upper = max(content, view)
                value = min(max(frac * content - pos, 0), upper - view) if content > view else 0
                adj.configure(value, 0, upper, adj.get_step_increment(), adj.get_page_increment(), view)
        self.zoom_btn.set_label("%d%%" % round(self.zoom * 100))
        self.mask_view.queue_draw()

    def _double_click(self, _gesture, n_press, x, y):
        """To 100% with the clicked point in the middle, and back; not while a click means something to a tool."""
        if n_press == 2 and not (self.cropping or self.masking or self.wb_btn.get_active()
                                 or self.tool_btns["Heal"].get_active()):
            self.set_zoom(not self.zoomed, at=(x, y))

    def set_zoom(self, on, animate=True, at=None):
        if on == self.zoomed:
            return
        self.zoomed = on
        if self.zoom_btn.get_active() != on:
            self.zoom_btn.set_active(on)
        policy = Gtk.PolicyType.AUTOMATIC if on else Gtk.PolicyType.NEVER
        self.scroller.set_policy(policy, policy)
        self.picture.set_can_shrink(True)
        self.picture.set_content_fit(Gtk.ContentFit.CONTAIN)    # never FILL: a box a pixel off the photo's shape would stretch it
        self.picture.set_halign(Gtk.Align.CENTER if on else Gtk.Align.FILL)
        self.picture.set_valign(Gtk.Align.CENTER if on else Gtk.Align.FILL)
        self.scroller.set_cursor_from_name("grab" if on else None)
        self._to_fit = False
        if on:
            if animate:                          # the 1:1 button or Z: from the fit size up to 100%
                fit = self.fit_zoom()
                self.zoom = fit
                self.zoom_target = 1.0
                middle = self.scroller.get_width() / 2, self.scroller.get_height() / 2
                self._anchor_at(*(at or middle))
                self._zoom_anchor = self._zoom_anchor[:2] + middle
            self._apply_zoom()
            if animate:
                self._start_zoom_animation()
        else:
            self.picture.set_size_request(-1, -1)
            self._zoom_anchor = None
            self.zoom_btn.set_label("Fit")
            self.region_view.clear()
            if self._zoom_tick:
                self.scroller.remove_tick_callback(self._zoom_tick)
                self._zoom_tick = 0
        self.mask_view.queue_draw()
        self.spot_view.queue_draw()
        if not on or self._last_png is None:
            self._request_preview()

    # -- the part in view, while zoomed ----------------------------------
    def _wants_region(self):
        """The view shows more of the photo's detail than the picture made for the whole window has."""
        if not self.zoomed or self._last_png is None:
            return False
        return max(self._photo_size()) * self.zoom_target * self.get_scale_factor() > self.fit_size() * 1.05

    def _made_from(self, stack):
        return (stack, self.clip_btn.get_active(), self.spot_panel.dust.get_active(), self.proof and tuple(self.proof.values()))

    # -- soft proofing ----------------------------------------------------
    def _build_proof(self):
        """See how an export would print: pick a printer or paper profile."""
        self.proof_btn = Gtk.MenuButton(label="Proof", tooltip_text="Soft proof: see how the photo will print")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8,
                      margin_start=8, margin_end=8)
        self._proof_paths = [None]
        self.proof_choice = Gtk.DropDown(model=Gtk.StringList.new(["Off"]), enable_search=True,
                                         expression=Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.proof_choice.update_property([Gtk.AccessibleProperty.LABEL], ["Proof profile"])
        self.proof_warn = Gtk.CheckButton(label="Gray out colors it cannot print")
        self.proof_choice.connect("notify::selected", lambda *_a: self._proof_changed())
        self.proof_warn.connect("toggled", lambda _b: self._proof_changed())
        box.append(self.proof_choice)
        box.append(self.proof_warn)
        screen = screen_color.profile()
        named = Gtk.Label(label="Screen profile: %s" % (os.path.basename(screen) if screen else "sRGB"),
                          css_classes=["dim-label", "caption"], xalign=0, wrap=True, max_width_chars=32,
                          tooltip_text=screen or "Photos are shown as sRGB; the desktop may convert that to the screen")
        box.append(named)
        pop = Gtk.Popover(child=box)
        pop.connect("show", lambda _p: self._load_proofs())
        self.proof_btn.set_popover(pop)
        return self.proof_btn

    def _load_proofs(self):
        if len(self._proof_paths) > 1:
            return

        def done(profiles):
            if len(self._proof_paths) > 1:
                return False
            self._proof_paths = [None] + [p["path"] for p in profiles]
            self.proof_choice.set_model(Gtk.StringList.new(["Off"] + [p["name"] for p in profiles]))
            return False
        self.engine.call("list_proof_profiles").add_done_callback(lambda f: GLib.idle_add(done, f.result().json))

    def _proof_changed(self):
        i = self.proof_choice.get_selected()
        path = self._proof_paths[i] if i < len(self._proof_paths) else None
        proof = {"profile": path, "warn": self.proof_warn.get_active()} if path else None
        if proof != self.proof:
            self.proof = proof
            self.proof_btn.set_label("Proofing" if proof else "Proof")
            self._request_preview()

    def _proof_args(self):
        """How the preview's colors are drawn: a soft proof, or else for the screen."""
        if self.proof:
            return {"proof": self.proof}
        return screen_color.args()

    def _view_moved(self):
        """Panned or zoomed: soon after, draw what came into view. Not once per pixel moved, and one at a time."""
        if self._view_timer or not self.zoomed:
            return
        self._view_timer = GLib.timeout_add(50, self._view_check)

    def _view_check(self):
        self._view_timer = 0
        if self.before_btn.get_active():
            self._sharpen_before(self._show_preview)
        elif self.compare_btn.get_active():
            self._sharpen_before(self._show_split)
        if self._zoom_tick or self._region_busy or not self._wants_region():
            return GLib.SOURCE_REMOVE        # each of these looks again when it is done
        if not self._region_current():
            self._request_region()
        return GLib.SOURCE_REMOVE

    def _region_current(self):
        """All that is in view is drawn, as sharp as this zoom shows it and with the edits as they are now."""
        rv = self.region_view
        part = part_in_view(picture_rect(self.scroller, self.picture), self.scroller.get_width(),
                            self.scroller.get_height(), 0)
        if part is None:
            return True
        return bool(rv.place and covers(rv.place, part) and rv.place[4] >= self._region_whole()[0] * 0.98
                    and rv.made_from == self._made_from(self._shown_stack()))

    def _region_whole(self):
        """The size the whole photo has at this zoom, in the screen's pixels; never more than its own."""
        w, h = self._photo_size()
        k = min(1.0, self.zoom_target * self.get_scale_factor())
        return max(1, round(w * k)), max(1, round(h * k))

    def _request_region(self, draft=False):
        part = part_in_view(picture_rect(self.scroller, self.picture), self.scroller.get_width(), self.scroller.get_height())
        if part is None:
            return
        size = max(self._region_whole())
        if draft and self._ms_per_px:
            # a slider in motion: on a slow computer a softer part, so that it keeps up
            pixels = part[2] * part[3] * size * size * 0.67
            size = int(size * min(1.0, max(0.4, (2 * DRAG_BUDGET_MS / (self._ms_per_px * pixels)) ** 0.5)))
        if self._whole_timer:
            GLib.source_remove(self._whole_timer)
            self._whole_timer = 0
        self._seq += 1
        seq = self._region_busy = self._seq
        made_from = self._made_from(self._shown_stack())
        dust = {"show_dust": True} if made_from[2] else {}
        fut = self.engine.call("preview", imgid=self.photo.imgid, size=size, region=part, stack=made_from[0],
                               format="png" if made_from[1] else "jpeg", **dust, **self._proof_args())
        fut.add_done_callback(lambda f: GLib.idle_add(self._region_done, seq, made_from, f))

    def _region_done(self, seq, made_from, fut):
        if self._region_busy == seq:
            self._region_busy = 0
        try:
            res = fut.result()
        except EngineError as e:
            if not self.window._engine_gone:
                self.status.set_text(str(e))
            return GLib.SOURCE_REMOVE
        if res.cancelled or seq < self._shown or not self.zoomed:
            return GLib.SOURCE_REMOVE
        if res.is_error:
            self.status.set_text(res.text)
            return GLib.SOURCE_REMOVE
        self._shown = seq
        try:
            self.region_view.show(self._texture(res.image_bytes, made_from[1]), res.raw["place"], made_from)
        except GLib.Error:
            self.status.set_text(NO_PREVIEW)
        self._note_size(res)
        if seq == self._seq:
            self.spinner.set_visible(False)
            if self._whole_from != made_from and not self._settle_id:
                # the histogram, and what a pan uncovers, come from the whole picture: once nothing else is wanted
                self._whole_timer = GLib.timeout_add(200, self._whole_due)
            self._view_moved()
        return GLib.SOURCE_REMOVE

    def _whole_due(self):
        self._whole_timer = 0
        self._request_whole(self.fit_size())
        return GLib.SOURCE_REMOVE

    def _note_size(self, res):
        own = res.raw.get("photo")
        if own and tuple(own) != self._own_size:
            self._own_size = tuple(own)
            if self.zoomed and not self._zoom_tick:
                self._apply_zoom()

    def reload_picture(self):
        """The file behind this photo was replaced (a merge made again): read its size again and render it afresh."""
        self._own_size = None
        self._last_png = None
        self._shown = 0
        self._before_png = None
        self.engine.call("get_metadata", imgid=self.photo.imgid).add_done_callback(
            lambda f: GLib.idle_add(self._info_reloaded, f))

    def _info_reloaded(self, fut):
        self._info_loaded(fut)
        self._request_preview()
        return GLib.SOURCE_REMOVE

    def _info_loaded(self, fut):
        try:
            d = fut.result().json.get("dimensions", {})
            self.img_w, self.img_h = int(d.get("width", 0)), int(d.get("height", 0))
            self._upright = None
            self.long_edge = max(self.img_w, self.img_h)
            self.info_meta = fut.result().json
        except (EngineError, ValueError, AttributeError, TypeError):
            pass
        self._fill_info()
        return GLib.SOURCE_REMOVE

    def _fill_info(self):
        meta = self.info_meta or {}
        dim = meta.get("dimensions") or {}
        size = "%d × %d" % (dim["width"], dim["height"]) if dim.get("width") and dim.get("height") else ""
        self.shot_label.set_text(shot_line(meta) or size)
        self.info_label.set_text("\n".join(info_lines(self.info_meta)) or os.path.basename(self.photo.path))

    def toggle_info(self):
        """The photo's file, camera and exposure over the picture (I)."""
        self.info_label.set_visible(not self.info_label.get_visible())

    # -- presets --------------------------------------------------------
    def _build_presets(self):
        self.preset_search = Gtk.SearchEntry(placeholder_text="Search presets")
        self.preset_search.connect("search-changed", lambda _e: self._fill_presets())
        self.preset_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroll = Gtk.ScrolledWindow(child=self.preset_box, min_content_height=320,
                                    min_content_width=300, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.preset_name = Gtk.Entry(placeholder_text="Name", hexpand=True)
        save = Gtk.Button(label="Save current", tooltip_text="Keep this photo's edits as a preset")
        save.connect("clicked", lambda _b: self._save_preset())
        self.preset_name.connect("activate", lambda _e: self._save_preset())
        row = Gtk.Box(spacing=6)
        row.append(self.preset_name)
        row.append(save)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8,
                      margin_bottom=8, margin_start=8, margin_end=8)
        for w in (self.preset_search, scroll, row):
            col.append(w)
        pop = Gtk.Popover(child=col)
        pop.connect("show", lambda _p: self._load_presets())
        pop.connect("closed", lambda _p: self._try_preset(None))
        self.preset_btn = Gtk.MenuButton(label="Presets", popover=pop,
                                         tooltip_text="Apply or save a preset")

    def _load_presets(self):
        if self._presets is not None:
            self._fill_presets()
            return

        def got(presets):
            self._presets = presets
            self._fill_presets()
        preset_list.fetch(self.engine, got)

    def _fill_presets(self):
        preset_list.fill(self.preset_box, self._presets or [], self.preset_search.get_text(), self._apply_preset,
                         self._try_preset)
        self._add_adaptive()

    def _add_adaptive(self):
        """Above the saved presets: the ones that find the sky or the subject and adjust only that."""
        query = self.preset_search.get_text().strip().lower()
        found = [a for a in local_adj.ADAPTIVE if query in a[0].lower() or query in "adaptive"]
        if not found:
            return
        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        group.append(Gtk.Label(label="Adaptive", xalign=0, css_classes=["heading"], margin_top=4, margin_start=8))
        for title, what, values in found:
            b = Gtk.Button(child=Gtk.Label(label=title, xalign=0), css_classes=["flat"],
                           tooltip_text="Blurs more the farther from what you click; change it in Masks" if what == "depth"
                           else "Finds the %s in this photo and adjusts only that; change it in Masks" % what)
            b.connect("clicked", lambda _b, what=what, values=values: self._apply_adaptive(what, values))
            group.append(b)
        self.preset_box.prepend(group)

    def _apply_adaptive(self, what, values):
        self.preset_btn.get_popover().popdown()
        self.mask_btn.set_active(True)
        self.local_panel._into = None
        self.subject.start(what, dict(values))

    def _try_preset(self, preset):
        """Show the photo as it would look with this preset, without applying it; None goes back to the photo as it is."""
        self._trying = preset
        if self._try_wait:
            GLib.source_remove(self._try_wait)
            self._try_wait = 0
        # a moment's rest, so that crossing the list neither draws every preset nor flickers between them
        self._try_wait = GLib.timeout_add(120, self._try_now)

    def _try_now(self):
        self._try_wait = 0
        preset, photo = self._trying, self.photo
        if preset is None:
            if self._try_png is not None:
                self._try_png = None
                self._show_preview()
            return GLib.SOURCE_REMOVE
        if self._try_busy:
            return GLib.SOURCE_REMOVE       # the newest one is asked for when the picture under way arrives
        self._flush_commit()                # the look goes on top of the saved edits
        self._try_busy = True

        def ready(f):
            self._try_busy = False
            if self.photo is not photo:
                return GLib.SOURCE_REMOVE
            if self._trying is preset:
                try:
                    self._try_png = f.result().image_bytes
                except EngineError:
                    self._try_png = None
                self._show_preview()
            elif self._trying is not None and not self._try_wait:
                self._try_now()
            return GLib.SOURCE_REMOVE
        self.engine.call("preview", imgid=photo.imgid, size=min(self.fit_size(), 1600), format="jpeg",
                         style=preset.name).add_done_callback(lambda f: GLib.idle_add(ready, f))
        return GLib.SOURCE_REMOVE

    def _flush_commit(self):
        if self._commit_id:
            GLib.source_remove(self._commit_id)
            self._commit()

    def _apply_preset(self, preset):
        self.preset_btn.get_popover().popdown()
        self._trying = None         # what was tried stays on screen until the real one replaces it
        if self._try_wait:
            GLib.source_remove(self._try_wait)
            self._try_wait = 0
        self._flush_commit()
        self._loading = True

        def counted(f):
            try:
                n = len(f.result().json)
            except (EngineError, ValueError):
                n = -1
            GLib.idle_add(self._begin_preset, preset, n)
        self.engine.call("get_history", imgid=self.photo.imgid).add_done_callback(counted)

    def _begin_preset(self, preset, n_before):
        # no length, no way to cut the history back: the step then undoes sliders only
        tag = (preset.name, n_before) if n_before >= 0 else None
        self._checkpoint_now(tag)
        self._amount_from = dict(self.values)
        self._send_preset(preset.name, preset.title)
        return GLib.SOURCE_REMOVE

    def _send_preset(self, name, title):
        def done(f):
            try:
                res = f.result()
            except EngineError as e:
                GLib.idle_add(self._preset_failed, str(e))
                return
            if res.is_error:
                GLib.idle_add(self._preset_failed, "Could not apply " + (title or name))
                return
            self.engine.call("get_history", imgid=self.photo.imgid).add_done_callback(
                lambda g: GLib.idle_add(self._history_loaded, g))
            GLib.idle_add(self.window.photo_edited, self.photo, True)
        self.window.busy_for(self.engine.call("apply_style", name=name,
                                              imgids=[self.photo.imgid])).add_done_callback(done)

    def _preset_failed(self, text):
        self._loading = False
        self._amount_from = None
        self._try_preset(None)
        self.status.set_text(text)
        return GLib.SOURCE_REMOVE

    def _checkpoint_now(self, tag=None):
        """An undo step of its own, never merged with a slider move."""
        self._end_amount()
        if self._group_id:
            GLib.source_remove(self._group_id)
            self._group_id = 0
        self._undo.append((dict(self.values), tag, self._extras_base or self._extras()))
        del self._undo[:-UNDO_LIMIT]
        self._redo.clear()
        self._sync_undo()

    def _save_preset(self):
        name = self.preset_name.get_text().strip()
        if not name:
            return
        self._flush_commit()

        def done(f):
            try:
                ok = not f.result().is_error
            except EngineError:
                ok = False
            if ok:
                self._presets = None
            GLib.idle_add(self.status.set_text, ("Saved preset " + name) if ok
                          else "Could not save the preset")
        self.engine.call("save_style", name=name, description="",
                         imgid=self.photo.imgid).add_done_callback(done)
        self.preset_name.set_text("")
        self.preset_btn.get_popover().popdown()

    # -- loading --------------------------------------------------------
    def _history_loaded(self, fut):
        try:
            history = fut.result().json
        except (EngineError, ValueError):
            history = []
        self.values = values_from_history(history)
        self.local_panel.set_adjustments(local_adj.from_history(history))
        self.spot_panel.set_spots(spots_mod.from_history(history))
        self.spot_view.queue_draw()
        self._extras_base = self._extras()
        nodes, kind = curve_mod.from_history(history)
        self.curve_panel.set_linked(nodes, kind)
        self.curve_panel.active = not curve_mod.is_identity(nodes)
        chans = curve_mod.channels_from_history(history)
        self.curve_panel.set_channels(chans)
        self.curve_panel.active_channels = not all(curve_mod.is_identity(n) for n, _k in chans.values())
        self.active_ops = {i["operation"] for i in history
                           if i.get("enabled") and i.get("multi_priority", 0) == 0}
        for key, (scale, label, s) in self._scales.items():
            scale.set_value(self.values[key])
            label.set_text(s.show(self.values[key]))
        self._update_dots()
        self._loading = False
        self._live_sent = dict(self.values)
        if self._amount_from is not None:
            before, self._amount_from = self._amount_from, None
            self._offer_amount(before)
        self._request_preview()
        self._send_state()
        waiting, self._tablet_waiting = self._tablet_waiting, ()
        for args in waiting:
            self.apply_live(*args)
        return GLib.SOURCE_REMOVE

    # -- the tablet -------------------------------------------------------
    def _send_live(self):
        """Tell a watching tablet which sliders moved, as they move."""
        changed = {k: v for k, v in self.values.items() if self._live_sent.get(k) != v}
        if changed:
            self._live_sent.update(changed)
            self.engine.live(imgid=self.photo.imgid, values=changed)

    _tablet_steps = ()            # the undo steps that came from a tablet, newest last
    _tablet_waiting = ()          # what a tablet did while the photo was still being read
    _reread_step = None
    _state_sent = None

    def apply_live(self, values, before=None, undo=False, mask=None):
        """A slider moved on a tablet: show it here at once. The tablet does the saving (a mask is saved here).

        `before` comes with the first values of a change and says what the sliders were: it is one undo step here.
        `undo` says the values are the tablet taking its last change back, which is this editor's undo too."""
        if self._loading:
            self._tablet_waiting = list(self._tablet_waiting)[-50:] + [(values, before, undo, mask)]
            return
        if undo and self._top_is_tablets():
            self.undo()
        elif before is not None:
            self._close_group_now()
            base = dict(self.values)
            base.update((k, v) for k, v in before.items() if k in base)
            self._checkpoint()
            self._undo[-1] = (base, None, self._undo[-1][2])
            self._tablet_steps = list(self._tablet_steps)[-50:] + [self._undo[-1]]
        a = self.local_panel.selected if self.masking else None
        if mask and a is not None:
            for key, value in mask.items():
                if key in local_adj.KEYS:
                    a.set(key, value)
            self.mask_view.peek()
            self._loading = True          # the step is made above; this must not make another
            self._local_changed()
            self._loading = False
            self._extras_base = self._extras()
            self._refresh_masks_soon()
        moved = [(k, v) for k, v in values.items() if k in self.values and self.values[k] != v]
        if not moved:
            return
        if not self._top_is_tablets():
            self._checkpoint()
        self._loading = True
        for key, value in moved:
            self.values[key] = self._live_sent[key] = value
            if key in self._scales:
                scale, label, s = self._scales[key]
                scale.set_value(value)
                label.set_text(s.show(value))
                self._dirty_ops.add(s.op)
                if value != s.neutral:      # the tablet saves it: known here, so that taking it back switches it off
                    self.active_ops.add(s.op)
        self._loading = False
        self._update_dots()
        self._drag_preview()
        self._schedule_settle()

    def _top_is_tablets(self):
        return bool(self._undo) and any(s is self._undo[-1] for s in self._tablet_steps)

    def _close_group_now(self):
        if self._group_id:
            GLib.source_remove(self._group_id)
            self._close_group()

    _mask_rows_id = 0

    def _refresh_masks_soon(self):
        """The mask's sliders here follow the tablet's, rebuilt once the finger pauses."""
        def later():
            self._mask_rows_id = 0
            self.local_panel.refresh()
            return GLib.SOURCE_REMOVE
        if self._mask_rows_id:
            GLib.source_remove(self._mask_rows_id)
        self._mask_rows_id = GLib.timeout_add(150, later)

    def tablet_kept(self, kept):
        """A reset or preset from a tablet, with what the engine kept of the edits before it: Undo puts them all back."""
        if self._undo and self._undo[-1] is self._reread_step:
            values, _tag, extras = self._undo[-1]
            box = {"to": {"snapshot": kept["snapshot"], "history_end": kept["history_end"]}}
            self._undo[-1] = (values, ("kept", box), extras)
            self._tablet_steps = list(self._tablet_steps)[-50:] + [self._undo[-1]]

    def _send_state(self):
        """Tell a watching tablet which mask is being worked on, so that it can show that mask's sliders."""
        a = self.local_panel.selected if self.masking else None
        mask = None if a is None or a.removed else {
            "title": local_title(a),
            "values": {s.key: a.value(s.key) for s in local_adj.SLIDERS if s.key not in local_adj.PARTNERS}}
        if mask != self._state_sent:
            self._state_sent = mask
            self.engine.live(imgid=self.photo.imgid, state={"mask": mask})

    def reread(self):
        """The photo was reset, or given a preset, from a tablet."""
        self._checkpoint_now()
        self._reread_step = self._undo[-1]
        self._tablet_steps = list(self._tablet_steps)[-50:] + [self._undo[-1]]
        self._loading = True
        self.engine.call("get_history", imgid=self.photo.imgid).add_done_callback(
            lambda g: GLib.idle_add(self._history_loaded, g))

    # -- editing --------------------------------------------------------
    _drag_timer = 0
    _drag_pending = False

    def _drag_preview(self):
        """A slider in motion changes many times per frame: the first change asks for a preview at once, the rest are
        folded into one request every 16 ms, so the interface does one round of work per frame."""
        if self._drag_timer:
            self._drag_pending = True
            return
        self._request_preview(self._draft_size())
        self._drag_timer = GLib.timeout_add(16, self._drag_tick)

    _ms_per_px = None            # how long the engine takes per pixel of a preview, measured on this machine
    _req_info = None

    def _draft_size(self):
        """The long edge to draw while something is being dragged: the sharpest picture the engine makes in about
        DRAG_BUDGET_MS here, between the old fixed draft size and the size of the view, so the picture stays crisp."""
        fit = self.fit_size()
        if not self._ms_per_px:
            return min(fit, DRAG_SIZE)
        edge = int((DRAG_BUDGET_MS / self._ms_per_px / 0.67) ** 0.5)
        return max(min(fit, DRAG_SIZE), min(fit, edge))

    def _drag_tick(self):
        self._drag_timer = 0
        if self._drag_pending:
            self._drag_pending = False
            self._drag_preview()
        return GLib.SOURCE_REMOVE

    def _on_slider(self, scale, s, label, reset=None):
        v = scale.get_value()
        # a small magnet: dragging near the default lands on it (not for the keys, whose steps are small)
        if (scale.get_state_flags() & Gtk.StateFlags.ACTIVE and v != s.neutral and s.key != "ashift.rotation"
                and abs(v - s.neutral) < (s.hi - s.lo) * 0.012):
            scale.set_value(s.neutral)
            return
        label.set_text(s.show(v))
        if reset is not None:
            edited = abs(v - s.neutral) > (s.hi - s.lo) * 1e-6
            reset.set_opacity(1.0 if edited else 0.0)
            reset.set_sensitive(edited)
        if self._loading:
            return
        if s.key == "ashift.rotation":
            self.crop_view.straighten()      # lines to level the horizon against, while the photo turns
        self._checkpoint()
        self.values[s.key] = v
        self._dirty_ops.add(s.op)
        self._update_dots()
        self._send_live()
        self._drag_preview()
        self._schedule_settle()
        self._schedule_commit()

    def toggle_bw(self):
        """Black and white is all the color taken out; the HSL luminance sliders are then the mix."""
        scale = self._scales["colorbalancergb.saturation_global"][0]
        scale.set_value(0 if scale.get_value() == -100 else -100)

    def _auto(self):
        fut = self.window.busy_for(self.engine.call("auto_settings", imgid=self.photo.imgid))
        fut.add_done_callback(lambda f: GLib.idle_add(self._auto_done, f))

    def _auto_done(self, fut):
        try:
            res = fut.result()
            values = res.json["values"]
        except Exception:
            self.status.set_text("Auto could not read this photo")
            return GLib.SOURCE_REMOVE
        if res.json.get("good"):
            self.status.set_text("This photo already looks good, so Auto left it alone")
            return GLib.SOURCE_REMOVE
        # one undo step for all of it: the group stays open while the sliders move
        self._checkpoint()
        for key, v in values.items():
            if key in self._scales:
                self._scales[key][0].set_value(v)
        return GLib.SOURCE_REMOVE

    def reset_photo(self):
        """Every edit of this photo back to its default: sliders, masks, spots, curve and presets. One undo step."""
        if self._loading:
            return
        self.mask_view.finish()
        self._flush_commit()
        if self._group_id:
            GLib.source_remove(self._group_id)
            self._group_id = 0
        self._loading = True
        before = (dict(self.values), self._extras())
        snapshot = {}

        def done():
            if snapshot:
                self._undo.append((before[0], (None, snapshot), before[1]))
                del self._undo[:-UNDO_LIMIT]
                self._redo.clear()
                self._sync_undo()
        self._engine_reset(snapshot, done)

    def _engine_reset(self, snapshot, then=lambda: None):
        """Clear the photo's history, noting in `snapshot` what brings it back, and reload the editor from it."""
        def got(f):
            try:
                res = f.result()
                data = None if res.is_error else res.json
            except Exception:       # noqa: BLE001 - a stopped engine: the window reports it
                data = None

            def finish():
                if data is None:
                    self._loading = False
                    self.status.set_text("Could not reset this photo")
                    return GLib.SOURCE_REMOVE
                snapshot.update(snapshot=data["snapshot"], history_end=data["history_end"])
                then()
                return self._after_revert()
            GLib.idle_add(finish)
        self.engine.call("reset_history", imgid=self.photo.imgid).add_done_callback(got)

    def change_history(self, **args):
        """Go to a step of the history or bring back a saved version; undo returns to what was there."""
        self._flush_commit()
        if self._group_id:
            GLib.source_remove(self._group_id)
            self._group_id = 0
        self._loading = True
        before = (dict(self.values), self._extras())
        step = {"args": args, "back": {}}

        def done():
            self._undo.append((before[0], ("history", step), before[1]))
            del self._undo[:-UNDO_LIMIT]
            self._redo.clear()
            self._sync_undo()
        self._engine_history(step, done)

    def _engine_history(self, step, then=lambda: None):
        def got(f):
            try:
                res = f.result()
                data = None if res.is_error else res.json
                said = res.text if res.is_error else ""
            except Exception as e:      # noqa: BLE001 - a stopped engine: the window reports it
                data, said = None, str(e)

            def finish():
                if data is None:
                    self._loading = False
                    self.status.set_text(said)
                    return GLib.SOURCE_REMOVE
                step["back"].update(snapshot=data["snapshot"], history_end=data["history_end"])
                then()
                return self._after_revert()
            GLib.idle_add(finish)
        self.engine.call("change_history", imgid=self.photo.imgid, **step["args"]).add_done_callback(got)

    # -- undo -----------------------------------------------------------
    def _checkpoint(self):
        """Remember the values as they are, unless this change joins an open step."""
        self._end_amount()
        if self._group_id:
            GLib.source_remove(self._group_id)
        else:
            self._undo.append((dict(self.values), None, self._extras_base or self._extras()))
            del self._undo[:-UNDO_LIMIT]
            self._redo.clear()
            self._sync_undo()
        self._group_id = GLib.timeout_add(UNDO_GROUP_MS, self._close_group)

    def _close_group(self):
        self._group_id = 0
        self._extras_base = self._extras()      # what the next undo step goes back to
        return GLib.SOURCE_REMOVE

    def _extras(self):
        """The edits that are not sliders (masks, spots and curves), copied, so an undo step can put them back."""
        panel = self.local_panel
        return {"locals": copy.deepcopy([a for a in panel.adjustments if not a.removed]),
                "sel": panel.selected.k if panel.selected is not None else None,
                "spots": copy.deepcopy(self.spot_panel.spots.spots),
                "curves": copy.deepcopy(self.curve_panel.curves())}

    def _restore_extras(self, extras):
        panel = self.local_panel
        now = {a.k: a for a in panel.adjustments}
        back = copy.deepcopy(extras["locals"])
        for a in back:
            if a.k in now:
                a.active_ops = set(now[a.k].active_ops)     # what the engine has switched on, so it can be switched off
        kept = {a.k for a in back}
        gone = []
        for k, a in now.items():
            if k not in kept:
                c = copy.deepcopy(a)
                c.removed = True            # saved as switched off, then dropped
                gone.append(c)
        panel.restore(back + gone, extras["sel"])
        self.spot_panel.spots.spots = copy.deepcopy(extras["spots"])
        self.spot_panel.spots.selected = None
        self.spot_panel.refresh()
        curves = copy.deepcopy(extras["curves"])
        if curves != self.curve_panel.curves():
            self._dirty_ops.add("rgbcurve")
        self.curve_panel.set_channels(curves)
        self.curve_panel.set_linked(*curves["rgb"])
        self.spot_view.queue_draw()
        self.mask_view.queue_draw()

    def _sync_undo(self):
        self.undo_btn.set_sensitive(bool(self._undo))
        self.redo_btn.set_sensitive(bool(self._redo))

    def _carry_tablet(self, step, to):
        """A tablet's step is still the tablet's after an undo or redo here has moved it to the other list."""
        if any(s is step for s in self._tablet_steps):
            self._tablet_steps = list(self._tablet_steps)[-50:] + [to]

    def undo(self):
        if self._undo:
            step = self._undo.pop()
            values, tag, extras = step
            self._redo.append((dict(self.values), tag, self._extras()))
            self._carry_tablet(step, self._redo[-1])
            self._restore(values, tag and ("revert", tag), extras)

    def redo(self):
        if self._redo:
            step = self._redo.pop()
            values, tag, extras = step
            self._undo.append((dict(self.values), tag, self._extras()))
            self._carry_tablet(step, self._undo[-1])
            self._restore(values, tag and ("again", tag), extras)

    def _restore(self, values, preset=None, extras=None):
        """Put the sliders back. `preset` is ("revert"|"again", (name, history length before))."""
        self._end_amount()
        if self._group_id:
            GLib.source_remove(self._group_id)
            self._group_id = 0
        self._dirty_ops.update(s.op for key, (_scale, _label, s) in self._scales.items() if self.values[key] != values[key])
        self._loading = True
        self.values = dict(values)
        for key, (scale, label, s) in self._scales.items():
            scale.set_value(self.values[key])
            label.set_text(s.show(self.values[key]))
        self._loading = False
        self._syncing = True          # the crop bar's own Angle slider follows, without writing back
        self.crop_angle.set_value(self.values.get("ashift.rotation", 0.0))
        self._syncing = False
        if extras is not None and not preset:
            self._restore_extras(extras)
        self._extras_base = self._extras()
        self._update_dots()
        self._sync_undo()
        self._send_live()              # a tablet follows an undo at once
        self._send_state()
        if preset:
            self._redo_preset(*preset)
            return
        self._request_preview()
        self._schedule_commit()

    def _redo_preset(self, how, tag):
        """Undo a preset by cutting the history back, or redo it by applying it again."""
        name, n_before = tag
        if name == "kept":          # a tablet's reset or preset: swap the edits for the ones kept, both ways alike
            self._flush_commit()
            self._loading = True

            def kept(f, box=n_before, imgid=self.photo.imgid):
                try:
                    now = f.result().json[0]
                except Exception:       # noqa: BLE001 - a stopped engine: the window reports it
                    GLib.idle_add(self._after_revert)
                    return
                to, box["to"] = box["to"], {"snapshot": now["snapshot"], "history_end": now["history_end"]}
                self.engine.call("reset_history", imgid=imgid, **to).add_done_callback(
                    lambda _f: GLib.idle_add(self._after_revert))
            self.engine.call("keep_history", imgids=[self.photo.imgid]).add_done_callback(kept)
            return
        if name == "history":       # `n_before` is the move and what undoes it
            self._flush_commit()
            self._loading = True
            if how == "again":
                self._engine_history(n_before)
            else:
                self.engine.call("reset_history", imgid=self.photo.imgid, **n_before["back"]).add_done_callback(
                    lambda _f: GLib.idle_add(self._after_revert))
            return
        if name is None:            # a reset: `n_before` is the engine's snapshot of the edits it took away
            self._flush_commit()
            self._loading = True
            if how == "again":
                self._engine_reset(n_before)
            else:
                self.engine.call("reset_history", imgid=self.photo.imgid, **n_before).add_done_callback(
                    lambda _f: GLib.idle_add(self._after_revert))
            return
        if how == "again":
            self._loading = True
            self._send_preset(name, None)
            return
        self._flush_commit()
        tool, args = revert_call(n_before, stack_for(self.values, self.active_ops))
        if tool == "render":
            args["input"] = {"imgid": self.photo.imgid}
        else:
            args["imgid"] = self.photo.imgid
        self.engine.call(tool, **args).add_done_callback(
            lambda _f: GLib.idle_add(self._after_revert))

    def _after_revert(self):
        self.engine.call("get_history", imgid=self.photo.imgid).add_done_callback(
            lambda g: GLib.idle_add(self._history_loaded, g))
        self.window.photo_edited(self.photo, True)
        return GLib.SOURCE_REMOVE

    def _update_dots(self):
        for sec in SECTIONS:
            on = is_edited(sec, self.values)
            self._dots[sec.id].set_visible(on)
            if sec.id in POPOUT_SECTIONS:
                self.tool_btns[POPOUT_SECTIONS[sec.id]].set_edited(on)
        self.bw_btn.set_active(self._is_bw())
        self._update_tool_dots()

    def _update_tool_dots(self):
        """The dots of the tools that are not sliders."""
        self.crop_btn.set_edited(any(abs(self.values.get(s.key, s.neutral) - s.neutral) > 0.005 for s in CROP_SLIDERS))
        self.mask_btn.set_edited(any(not a.removed for a in self.local_panel.adjustments))
        self.tool_btns["Heal"].set_edited(bool(self.spot_panel.spots.spots))
        self.tool_btns["Tone curve"].set_edited(not all(curve_mod.is_identity(n) for n, _k in self.curve_panel.curves().values()))

    def _is_bw(self):
        return self.values.get("colorbalancergb.saturation_global") == -100

    def _schedule_settle(self):
        if self._settle_id:
            GLib.source_remove(self._settle_id)
        self._settle_id = GLib.timeout_add(SETTLE_MS, self._settle)

    def _settle(self):
        self._settle_id = 0
        self._request_preview()
        return GLib.SOURCE_REMOVE

    def fit_size(self):
        """The long edge, in pixels, of the picture when the whole photo is shown: as many pixels as the
        screen gives it (a high-density screen has more than the window's size), never more than the photo has."""
        shown = max(self.scroller.get_width(), self.scroller.get_height()) * self.get_scale_factor()
        return max(PREVIEW_SIZE, min(int(shown), self.long_edge or PREVIEW_SIZE, ZOOM_MAX))

    def _show_interim(self, data, rank):
        """A stand-in picture while the real render is made; never over a better one or over the render itself."""
        if self._shown or self._last_png is not None or rank <= self._interim or not data:
            return
        try:
            self.picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        except GLib.Error:
            return
        self._interim = rank
        self._update_histogram(data)

    def _quick_look(self):
        """The camera's own stored preview, sharper than the grid's thumbnail and there at once even for a big raw."""
        imgid, pending = self.photo.imgid, self.photo

        def done(f):
            try:
                res = f.result()
                data = None if res.is_error or res.cancelled else res.image_bytes
            except Exception:
                data = None
            if data:
                GLib.idle_add(lambda: self.photo is pending and self._show_interim(data, 1) and False)
        try:
            self.engine.call("thumbnail", imgid=imgid, size=PREVIEW_SIZE, quick=True).add_done_callback(done)
        except Exception:
            pass

    def _look_key(self, stack):
        """What a kept picture was made from besides the file: the history the engine holds (the stack goes on top of it)
        and the edits being previewed. Asked on a worker, so the window is not held up."""
        try:
            hist = self.engine.call("get_history", imgid=self.photo.imgid).result(10).json
        except Exception:
            return None
        return [hist, stack]

    def _stored_look(self, stack, size):
        """The finished picture kept from an earlier session for this photo and these edits, when there is one."""
        photo = self.photo
        path = photo.path

        def work():
            key = self._look_key(stack)
            data = preview_store().get(path, key, size) if key is not None else None
            if data:
                GLib.idle_add(lambda: self.photo is photo and self._show_interim(data, 2) and False)
        threading.Thread(target=work, daemon=True).start()

    def _keep_look(self, stack, size, data):
        path = self.photo.path

        def work():
            key = self._look_key(stack)
            if key is not None:
                preview_store().put(path, key, size, data)
        threading.Thread(target=work, daemon=True).start()

    def _request_preview(self, size=None):
        if self.window is not None:
            self.window._last_activity = time.monotonic()
        if self._wants_region():
            if size is None and self._region_current():
                if self._whole_from != self.region_view.made_from:
                    self._request_whole(self.fit_size())        # the last draft was already the finished picture
            else:
                self._request_region(size is not None)
        else:
            self._request_whole(size or self.fit_size())

    def _request_whole(self, size):
        self._seq += 1
        seq = self._seq
        stack = self._shown_stack()
        if self._last_png is None:
            self.spinner.set_visible(True)     # only for the first picture; a wheel over the photo while you work is a distraction
            if not self._shown and self._interim < 2:
                self._stored_look(stack, size)
        self._req_info = getattr(self, "_req_info", None) or {}
        self._req_info[seq] = (GLib.get_monotonic_time(), size, stack)
        for old in [k for k in self._req_info if k < seq - 20]:
            del self._req_info[old]
        # a JPEG is several times faster to make than a PNG; the clipping paint needs exact pixels, so it asks for a PNG
        fmt = "png" if self.clip_btn.get_active() else "jpeg"
        dust = {"show_dust": True} if self.spot_panel.dust.get_active() else {}
        fut = self.engine.call("preview", imgid=self.photo.imgid, size=size, format=fmt, stack=stack, **dust, **self._proof_args())
        fut.add_done_callback(lambda f, seq=seq: GLib.idle_add(self._preview_done, seq, f))

    def _shown_stack(self):
        """The whole edit as the preview draws it."""
        develop = stack_for(self._render_values(), self.active_ops)
        if self.cropping and self._turned_only():       # no trimming while the crop is being set: show what goes
            for entry in develop:
                if entry["operation"] == "ashift" and "params" in entry:
                    entry["params"]["cropmode"] = 0
        return (self._curve_stack() + develop
                + local_adj.stack(self.local_panel.adjustments) + self.spot_panel.spots.entries())

    # -- white balance eyedropper ---------------------------------------
    def _wb_toggled(self, btn):
        if btn.get_active():
            self._end_compare()
        self.picture.set_cursor_from_name("crosshair" if btn.get_active() else None)
        if btn.get_active():
            self.status.set_text(WHITE_HINT)
        else:
            self.status.clear(WHITE_HINT)

    def _wb_click(self, gesture, _n, x, y):
        if not (self.wb_btn.get_active() or self._range_pick):
            return
        rx, ry, rw, rh = self.mask_view._rect()
        ok, point = self._overlay_box.compute_point(self.mask_view, Graphene.Point().init(x, y))
        if not ok or rw <= 0 or rh <= 0 or not (rx <= point.x <= rx + rw and ry <= point.y <= ry + rh):
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if self._range_pick:
            self._picked_color((point.x - rx) / rw, (point.y - ry) / rh)
            return
        self.pick_white_balance((point.x - rx) / rw, (point.y - ry) / rh)

    def _fix_eye(self):
        def clicked(r, g, b):
            x, y = self._picked_at
            if not self.local_panel.add_eye(x, y, round(self.spot_panel.spots.radius * 1.2, 4), (r, g, b)):
                self.status.set_text("All the masks are in use; remove one in Masks first")
            else:
                self.status.set_text("Eye fixed. It is in Masks, to adjust or remove")
        self._pick_color(clicked)

    def _pick_color(self, done):
        """The next click on the photo hands the color there to `done(r, g, b)`."""
        self.wb_btn.set_active(False)
        self._range_pick = done
        self.picture.set_cursor_from_name("crosshair")
        self.status.set_text("Click a spot on the photo")

    def _picked_color(self, fx, fy):
        done, self._range_pick = self._range_pick, None
        self._picked_at = (fx, fy)
        self.picture.set_cursor_from_name(None)
        self.status.set_text("")
        if self._last_png is None:
            return
        loader = GdkPixbuf.PixbufLoader()      # the preview is a JPEG, or a PNG while clipping is shown
        loader.write(self._last_png)
        loader.close()
        shot = loader.get_pixbuf()
        data, stride, step = shot.get_pixels(), shot.get_rowstride(), shot.get_n_channels()
        w, h = shot.get_width(), shot.get_height()
        # the average of a few pixels, so one speck of noise does not decide
        spot = [y * stride + x * step for x in range(max(int(fx * w) - 1, 0), min(int(fx * w) + 2, w))
                for y in range(max(int(fy * h) - 1, 0), min(int(fy * h) + 2, h))]
        r, g, b = (sum(data[at + c] for at in spot) / len(spot) / 255 for c in range(3))
        done(r, g, b)

    def _wb_presets(self):
        """A menu of light sources; choosing one sets Temp and Tint for it."""
        drop = Gtk.DropDown.new_from_strings(["Preset\u2026"] + [p[0] for p in WB_PRESETS])
        drop.set_hexpand(True)
        drop.update_property([Gtk.AccessibleProperty.LABEL], ["White balance preset"])

        def chosen(d, _p):
            i = d.get_selected()
            if i == 0:
                return
            d.set_selected(0)          # the sliders say where things stand; the menu only sets them
            _name, kelvin, tint = WB_PRESETS[i - 1]
            fut = self.window.busy_for(self.engine.call("pick_white_balance", imgid=self.photo.imgid,
                                                        kelvin=kelvin, tint=tint))
            fut.add_done_callback(lambda f: GLib.idle_add(self._wb_done, f))
        drop.connect("notify::selected", chosen)
        return drop

    def pick_white_balance(self, x, y):
        """Set Temp and Tint so that the point at these fractions of the picture comes out gray."""
        self.wb_btn.set_active(False)
        fut = self.window.busy_for(self.engine.call("pick_white_balance", imgid=self.photo.imgid, x=x, y=y,
                                                    stack=self._shown_stack()))
        fut.add_done_callback(lambda f: GLib.idle_add(self._wb_done, f))

    def _wb_done(self, fut):
        try:
            res = fut.result()
            if res.is_error:
                self.status.set_text(res.text)
                return GLib.SOURCE_REMOVE
            values = res.json
        except Exception:
            self.status.set_text("Could not read the white balance there")
            return GLib.SOURCE_REMOVE
        self._checkpoint()     # one undo step for the two sliders
        for name, v in values.items():
            self._scales["channelmixerrgb." + name][0].set_value(v)
        return GLib.SOURCE_REMOVE

    def _preview_done(self, seq, fut):
        try:
            res = fut.result()
        except EngineError as e:
            if not self.window._engine_gone:        # the window shows one error for a stopped engine
                self.status.set_text(str(e))
            return GLib.SOURCE_REMOVE
        info = (self._req_info or {}).pop(seq, None)
        if not self.photo or not self.window:
            return GLib.SOURCE_REMOVE
        if info and not res.cancelled and not res.is_error and info[1] <= self.fit_size():
            ms = (GLib.get_monotonic_time() - info[0]) / 1000.0
            per = ms / (info[1] * info[1] * 0.67)
            self._ms_per_px = per if not self._ms_per_px else 0.7 * self._ms_per_px + 0.3 * per
        if res.cancelled or seq < self._shown:
            return GLib.SOURCE_REMOVE   # a newer request is on its way or already shown
        if res.is_error:
            self.status.set_text(res.text)
        else:
            self._shown = seq
            self._update_histogram(res.image_bytes)
            self._last_png = res.image_bytes
            if self._trying is None and not self._try_wait:
                self._try_png = None        # the preset that was tried is applied, and this is the photo with it
            self._whole_from = self._made_from(info[2]) if info else None
            if self.region_view.made_from != self._whole_from:
                self.region_view.clear()        # it shows other edits than the whole picture now does
            self._show_preview()
            self._note_size(res)
            if self.zoomed:
                self._view_moved()
            if info and seq == self._seq and not self.clip_btn.get_active() and not self.spot_panel.dust.get_active() and info[1] == self.fit_size():
                self._keep_look(info[2], info[1], res.image_bytes)      # the next session opens this photo at once
                self.window.keep_preview(self.photo, res.image_bytes)   # and so does going back to it now
        if seq == self._seq:
            self.spinner.set_visible(False)
            if not res.is_error and info and info[1] == self.fit_size():
                self.window.prefetch_neighbors(self.photo, info[1])     # the next and previous photo, ready before you ask
        return GLib.SOURCE_REMOVE

    def _on_clip(self, _btn):
        self._show_preview()
        if self.clip_btn.get_active():
            self._request_preview()    # the picture on screen may be a JPEG, whose clipped pixels are no longer exact

    @staticmethod
    def _texture(data, clipping):
        """The picture to draw from an encoded one, with the clipped pixels painted when asked."""
        if not clipping:
            return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
        loader = GdkPixbuf.PixbufLoader()
        loader.write(data)
        loader.close()
        pb = loader.get_pixbuf()
        data, row, pitch = pb.get_pixels(), pb.get_width() * pb.get_n_channels(), pb.get_rowstride()
        if pitch != row:            # rows are padded to four bytes, which would shift the colors along
            data = b"".join(data[y * pitch:y * pitch + row] for y in range(pb.get_height()))
        data = clip_paint(data, pb.get_n_channels())
        pb = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, pb.get_has_alpha(),
                                             8, pb.get_width(), pb.get_height(), row)
        return Gdk.Texture.new_for_pixbuf(pb)

    def _show_preview(self):
        """Show the newest preview, or the unedited photo, with clipping painted when asked."""
        other = self._try_png or (self._before_png if self.before_btn.get_active() else None)
        self.region_view.set_visible(not other)
        png = other or self._last_png
        if png is None:
            return
        try:
            self.picture.set_paintable(self._texture(png, self.clip_btn.get_active()))
            self.status.clear(NO_PREVIEW)
        except GLib.Error:
            self.status.set_text(NO_PREVIEW)

    def _on_before(self, btn):
        # the button names what a click shows next: "Before" while the edit is on screen, "After" while the original is
        btn.set_label("After" if btn.get_active() else "Before")
        btn.set_tooltip_text("Show the edited photo again (backslash key)" if btn.get_active()
                             else "Show the photo without any edits (backslash key)")
        if btn.get_active():
            self.compare_btn.set_active(False)
            self._fetch_before(self._show_preview)
        else:
            self._before_png = None          # the framing may change before it is asked for again
            self._show_preview()

    def _on_compare(self, btn):
        if btn.get_active():
            self.before_btn.set_active(False)
            self._fetch_before(self._show_split)
        else:
            self._before_png = None
            self.split_view.set_visible(False)
            self.split_view.texture = None

    def _show_split(self):
        if not self.compare_btn.get_active():
            return
        try:
            self.split_view.texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(self._before_png))
        except GLib.Error:
            self.status.set_text("could not show the unedited photo")
            return
        self.split_view.set_visible(True)
        self.split_view.queue_draw()

    def _fetch_before(self, show):
        """Ask for the photo without its edits, framed as it is now, then `show` it."""
        if self._before_png is not None:
            show()
            return
        photo = self.photo
        fut = self.engine.call("render", input={"imgid": photo.imgid}, width=1600, height=1600, unedited=True)

        def ready(f):
            if self.photo is not photo:
                return GLib.SOURCE_REMOVE
            try:
                self._before_png = f.result().image_bytes
            except EngineError:
                self._before_png = None
            if self._before_png is None:
                self.before_btn.set_active(False)
                self.compare_btn.set_active(False)
                self.status.set_text("could not render the unedited photo")
            elif self.before_btn.get_active() or self.compare_btn.get_active():
                show()
                self._sharpen_before(show)
            return GLib.SOURCE_REMOVE

        fut.add_done_callback(lambda f: GLib.idle_add(ready, f))

    def _sharpen_before(self, show):
        """Zoomed in, the original is wanted as sharp as the edit it is compared with: that takes longer, so it follows."""
        if not self._wants_region() or self._before_sharp or self._before_png is None:
            return
        photo, first = self.photo, self._before_png
        size = max(self._region_whole())
        if first is self._before_big[0] and size <= self._before_big[1] * 1.05:
            return
        self._before_sharp = True
        fut = self.engine.call("render", input={"imgid": photo.imgid}, width=size, height=size, unedited=True, format="jpeg")

        def ready(f):
            self._before_sharp = False
            try:
                data = f.result().image_bytes
            except EngineError:
                data = None
            if data and self.photo is photo and self._before_png is first:
                self._before_png = data
                self._before_big = (data, size)
                show()
            return GLib.SOURCE_REMOVE
        fut.add_done_callback(lambda f: GLib.idle_add(ready, f))

    def _end_compare(self):
        """A tool that changes the framing, or draws on the picture, takes over from before and after."""
        self.compare_btn.set_active(False)
        self.before_btn.set_active(False)

    # -- how strongly a preset applies -------------------------------------
    def _build_amount_bar(self):
        self._amount_from = None      # slider values from just before the preset being applied
        self._amount_ends = None      # {key: (without the preset, with all of it)}
        self.amount = Gtk.Scale(adjustment=Gtk.Adjustment(value=100, lower=0, upper=200, step_increment=5, page_increment=25),
                                draw_value=True, digits=0, value_pos=Gtk.PositionType.RIGHT, width_request=260)
        self.amount.set_format_value_func(lambda _s, v: "%d%%" % round(v))
        self.amount.add_mark(100, Gtk.PositionType.BOTTOM, None)
        scalekeys.attach(self.amount)
        wheel.ignore(self.amount)
        self.amount.update_property([Gtk.AccessibleProperty.LABEL], ["Preset amount"])
        self.amount.connect("value-changed", self._amount_changed)
        done = Gtk.Button(label="Done")
        done.connect("clicked", lambda _b: self._end_amount())
        self.amount_bar = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=4, margin_bottom=4, visible=False)
        for w in (Gtk.Label(label="Preset amount"), self.amount, done):
            self.amount_bar.append(w)
        return self.amount_bar

    def _offer_amount(self, before):
        ends = {k: (before[k], v) for k, v in self.values.items()
                if k in before and before[k] != v and not k.startswith(("ashift.", "crop.", "clipping.", "flip."))}
        if not ends:
            return
        self.amount.set_value(100)
        self._amount_ends = ends
        self.amount_bar.set_visible(True)

    def _end_amount(self):
        self._amount_ends = None
        self.amount_bar.set_visible(False)

    def _amount_changed(self, scale):
        if not self._amount_ends or self._loading:
            return
        share = scale.get_value() / 100.0
        self._loading = True
        for key, (without, full) in self._amount_ends.items():
            v = without + (full - without) * share
            if key in self._scales:
                slider, label, s = self._scales[key]
                slider.set_value(v)          # which keeps it inside the slider's range
                v = slider.get_value()
                label.set_text(s.show(v))
                self._dirty_ops.add(s.op)
            self.values[key] = v
        self._loading = False
        self._update_dots()
        self._send_live()
        self._drag_preview()
        self._schedule_settle()
        self._schedule_commit()

    # -- the crop tool --------------------------------------------------
    def _build_crop_bar(self):
        shapes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        pop = Gtk.Popover(child=shapes)
        self.crop_shape_btn = Gtk.MenuButton(label="Free", popover=pop, tooltip_text="The shape the crop keeps while you drag it")
        sixteen = ("16:9", 16 / 9)
        rest = tuple(a for a in ASPECTS[1:] if a != sixteen)
        for name, ratio in (("Original", "original"), sixteen) + rest + (("Free", None),):
            b = Gtk.Button(label=name, css_classes=["flat"])
            b.connect("clicked", lambda _b, n=name, r=ratio: (pop.popdown(), self._choose_shape(n, r)))
            shapes.append(b)
        swap = Gtk.Button(icon_name="object-rotate-right-symbolic", tooltip_text="Turn the crop from landscape to portrait and back")
        swap.connect("clicked", lambda _b: self._swap_shape())
        self.crop_angle = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, draw_value=True, digits=2, value_pos=Gtk.PositionType.RIGHT,
                                    adjustment=Gtk.Adjustment(value=0, lower=-45, upper=45, step_increment=0.05, page_increment=1),
                                    width_request=200,
                                    tooltip_text="Straighten: turn the photo to level the horizon. The wheel turns it finely, "
                                                 "with Shift faster")
        scalekeys.attach(self.crop_angle)
        wheel.turns(self.crop_angle)
        self.crop_angle.update_property([Gtk.AccessibleProperty.LABEL], ["Angle"])
        self.crop_angle.connect("value-changed", self._crop_angle_changed)
        reset = Gtk.Button(label="Reset", tooltip_text="Put the whole photo back and straighten it")
        reset.connect("clicked", lambda _b: self._crop_reset())
        done = Gtk.Button(label="Done", css_classes=["suggested-action"], tooltip_text="Apply the crop (Return)")
        done.connect("clicked", lambda _b: self.crop_btn.set_active(False))
        self.crop_bar = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=12, visible=False,
                                css_classes=["osd", "toolbar"])
        self.crop_size = Gtk.Label(css_classes=["dim-label", "numeric"], tooltip_text="The size of the cropped photo in pixels")
        guide = Gtk.Button(label="Guides", tooltip_text="Thirds, golden ratio, diagonals, grid or nothing (O)")
        guide.connect("clicked", lambda _b: self._next_guide())
        self.level_btn = Gtk.ToggleButton(label="Level", tooltip_text="Draw a line along the horizon or an upright edge "
                                                                      "and the photo is straightened to it")
        self.level_btn.connect("toggled", self._set_leveling)
        auto_level = Gtk.Button(label="Auto level", tooltip_text="Straighten the photo from the lines in it")
        auto_level.connect("clicked", lambda _b: self._auto_level())
        self.perspective_btn = Gtk.MenuButton(label="Perspective", tooltip_text="Make converging lines straight again")
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.perspective_items = []
        for label, how in (("Straighten verticals", False), ("Verticals and horizontals", True), ("Remove the correction", None)):
            item = Gtk.Button(child=Gtk.Label(label=label, xalign=0), css_classes=["flat"])
            item.connect("clicked", lambda _b, how=how: (pop.popdown(), self._auto_perspective(how)))
            box.append(item)
            self.perspective_items.append(item)
        pop.set_child(box)
        self.perspective_btn.set_popover(pop)
        for w in (self.crop_shape_btn, swap, guide, self.level_btn, auto_level, self.perspective_btn, Gtk.Label(label="Angle"), self.crop_angle, self.crop_size, reset, done):
            self.crop_bar.append(w)
        return self.crop_bar

    def _set_leveling(self, btn):
        self.crop_view.on_level = self._level if btn.get_active() else None
        self.crop_view.set_cursor_from_name("crosshair" if btn.get_active() else None)

    def _level(self, turn):
        self.level_btn.set_active(False)
        self.crop_angle.set_value(max(-45.0, min(45.0, self.values.get("ashift.rotation", 0.0) + turn)))

    def _auto_level(self):
        photo = self.photo
        fut = self.engine.call("detect_level", imgid=photo.imgid, stack=self._shown_stack())

        def done(res):
            if self.photo is not photo or not self.cropping:
                return False
            if res.is_error or not res.json.get("found"):
                self.status.set_text(res.text if res.is_error else "No clear horizon or upright line; use Level and draw one")
            else:
                self.status.set_text("")
                self._level(res.json["tilt"])
            return False

        def heard(f):
            try:
                GLib.idle_add(done, f.result())
            except EngineError as e:
                GLib.idle_add(self.status.set_text, str(e))
        fut.add_done_callback(heard)

    def _auto_perspective(self, full):
        """Fit the perspective to the photo's lines; `full` levels the horizontals too, None takes it off."""
        if full is None:
            self._set_geometry(0.0, 0.0, 0.0)
            return
        photo = self.photo
        fut = self.engine.call("auto_perspective", imgid=photo.imgid, stack=self._shown_stack(), full=full)

        def done(res):
            if self.photo is not photo or not self.cropping:
                return False
            if res.is_error or not res.json.get("found"):
                self.status.set_text(res.text if res.is_error else "Not enough straight lines to correct the perspective")
            else:
                self.status.set_text("")
                self._set_geometry(res.json["rotation"], res.json["lensshift_v"], res.json["lensshift_h"])
            return False

        def heard(f):
            try:
                GLib.idle_add(done, f.result())
            except EngineError as e:
                GLib.idle_add(self.status.set_text, str(e))
        fut.add_done_callback(heard)

    def _set_geometry(self, rotation, vertical, horizontal):
        """Angle and both perspective sliders at once, as one undo step; the numbers are the module's own."""
        self._checkpoint()
        values = dict(self.values)
        for key, param in (("ashift.rotation", rotation), ("ashift.lensshift_v", vertical), ("ashift.lensshift_h", horizontal)):
            s = self._scales[key][2]
            values[key] = max(s.lo, min(s.hi, param / s.factor))
        self._dirty_ops.add("ashift")
        self._restore(values)
        self._syncing = True
        self.crop_angle.set_value(self.values["ashift.rotation"])
        self._syncing = False

    def _set_cropping(self, on):
        if not on:
            self.level_btn.set_active(False)
        if on:
            self._end_compare()
        if on == self.cropping:
            return
        self.cropping = on
        for side in ("start", "end", "top", "bottom"):
            getattr(self.picture, "set_margin_" + side)(14 if on else 0)      # room to take hold of the handles
        if on:
            self._only_tool(self.crop_btn)
            if self.zoomed:
                self.zoom_btn.set_active(False)
            self._lock_shape()
            self._syncing = True
            self.crop_angle.set_value(self.values.get("ashift.rotation", 0.0))
            self._syncing = False
        self.crop_bar.set_visible(on)
        self._show_crop_size()
        self.crop_view.queue_draw()
        self.mask_view.queue_draw()
        self._request_preview()          # the whole frame while the crop is being set, the cropped photo after

    def _lock_shape(self):
        """The tool opens holding a shape: the crop's own, or the photo's for a photo not yet cropped."""
        pt = self.picture.get_paintable()       # still the cropped photo
        l, t, r, b = self._crop_get()
        if pt and pt.get_intrinsic_height() and r > l:
            self._upright = pt.get_intrinsic_width() / pt.get_intrinsic_height() * (b - t) / (r - l) >= 1
        name, ratio = shape_of((l, t, r, b), self._picture_ratio())
        self.crop_aspect_name, self.crop_aspect = name, ratio
        self.crop_shape_btn.set_label(name)

    def _turned_only(self):
        """The angle, when the photo is straightened and not otherwise bent: the turned picture can then be shown whole."""
        v = self.values
        bent = v.get("ashift.lensshift_v") or v.get("ashift.lensshift_h")
        return 0.0 if bent else v.get("ashift.rotation", 0.0)

    def _crop_window(self, shown):
        if not (self.img_w and self.img_h):
            return (0.0, 0.0, 1.0, 1.0)
        big, small = max(self.img_w, self.img_h), min(self.img_w, self.img_h)
        w, h = (big, small) if self._picture_ratio() >= 1 else (small, big)
        return crop_window(w, h, self._turned_only(), shown)

    def _render_values(self):
        """The values the preview is drawn from: the crop is left out while its tool is open, so the whole frame shows."""
        if not self.cropping:
            return self.values
        v = dict(self.values)
        v["crop.cx"] = v["crop.cy"] = 0.0
        v["crop.cw"] = v["crop.ch"] = 100.0
        return v

    def _over_crop_bar(self, x, y):
        ok, rect = self.crop_bar.compute_bounds(self._overlay_box)
        return bool(ok and self.crop_bar.get_visible() and rect.get_x() <= x <= rect.get_x() + rect.get_width()
                    and rect.get_y() <= y <= rect.get_y() + rect.get_height())

    def _crop_get(self):
        v = self.values
        return (v["crop.cx"] / 100, v["crop.cy"] / 100, v["crop.cw"] / 100, v["crop.ch"] / 100)

    def _picture_ratio(self):
        pt = self.picture.get_paintable()
        w, h = (pt.get_intrinsic_width(), pt.get_intrinsic_height()) if pt else (0, 0)
        if self.img_w and self.img_h:      # the sensor's size: a camera held upright stores it lying down
            upright = self.img_w >= self.img_h if self._upright is None else self._upright
            big, small = max(self.img_w, self.img_h), min(self.img_w, self.img_h)
            return big / small if upright else small / big
        return w / h if w and h else 1.5

    def _crop_shape(self):
        """The crop's shape in fractions of the picture (the picture is not square)."""
        return self.crop_aspect / self._picture_ratio() if self.crop_aspect else None

    def _crop_set(self, rect):
        """Move the frame. The picture shown is the whole frame whatever the crop, so only the saved edit changes."""
        self._loading = True
        for key, frac in zip(("crop.cx", "crop.cy", "crop.cw", "crop.ch"), rect):
            self.values[key] = frac * 100
            if key in self._scales:
                self._scales[key][0].set_value(frac * 100)
        self._loading = False
        self._dirty_ops.add("crop")
        self._update_dots()
        self._schedule_commit()
        self.crop_view.queue_draw()
        self._show_crop_size()

    def _crop_released(self):
        self.crop_view.queue_draw()

    def _choose_shape(self, name, ratio):
        self._checkpoint()
        self.crop_aspect_name = name
        self.crop_shape_btn.set_label(name)
        self.crop_aspect = self._picture_ratio() if ratio == "original" else ratio
        shape = self._crop_shape()
        if shape:
            self._crop_set(crop_fit(shape, self._crop_get()))

    def _frame_pixels(self):
        """Width and height of the whole picture as the crop tool shows it: turned upright, and trimmed by the angle."""
        if not (self.img_w and self.img_h):
            return None
        big, small = max(self.img_w, self.img_h), min(self.img_w, self.img_h)
        w, h = (big, small) if self._picture_ratio() >= 1 else (small, big)
        return trimmed_size(w, h, self.values.get("ashift.rotation", 0.0))

    def _show_crop_size(self):
        size = self._frame_pixels()
        l, t, r, b = self._crop_get()
        self.crop_size.set_text("%d \u00d7 %d" % (round(size[0] * (r - l)), round(size[1] * (b - t))) if size else "")

    def _swap_shape(self):
        """Landscape to portrait and back (X while cropping)."""
        size = self._frame_pixels()
        if not size:
            return
        self._checkpoint()
        if self.crop_aspect:
            self.crop_aspect = 1 / self.crop_aspect
        self._crop_set(swap_frame(self._crop_get(), *size))
        self._crop_released()
        self.crop_view.queue_draw()

    def _next_guide(self):
        self.status.set_text("Crop guide: %s" % self.crop_view.next_guide())

    def save_now(self):
        """Save what is still waiting for its delay, before something else changes the photo."""
        self._flush_commit()

    def _crop_angle_changed(self, scale):
        if self._syncing:
            return
        key = "ashift.rotation"
        if key in self._scales:
            self._scales[key][0].set_value(scale.get_value())
        self._show_crop_size()

    def _crop_reset(self):
        self._checkpoint()
        self.crop_aspect, self.crop_aspect_name = self._picture_ratio(), "Original"
        self.crop_shape_btn.set_label("Original")
        self._crop_set((0.0, 0.0, 1.0, 1.0))
        self.crop_angle.set_value(0.0)

    def crop_to(self, ratio):
        """Crop to a shape (None: the whole photo), centered; one undo step."""
        frame = self.img_w / self.img_h if self.img_w and self.img_h else 1.5
        l, t, r, b = crop_for_aspect(ratio, frame)
        self._checkpoint()
        for key, v in (("crop.cx", l), ("crop.cy", t), ("crop.cw", r), ("crop.ch", b)):
            if key in self._scales:
                self._scales[key][0].set_value(v)

    # -- histogram ------------------------------------------------------
    def _update_histogram(self, png):
        """Count the preview's pixels off the UI thread; the newest picture wins."""
        self._hist_seq += 1
        mine = self._hist_seq

        def work():
            try:
                loader = GdkPixbuf.PixbufLoader()
                loader.write(png)
                loader.close()
                pb = loader.get_pixbuf()
                if pb.get_width() > HISTOGRAM_WIDTH:
                    pb = pb.scale_simple(HISTOGRAM_WIDTH,
                                         max(1, pb.get_height() * HISTOGRAM_WIDTH // pb.get_width()),
                                         GdkPixbuf.InterpType.BILINEAR)
                hist = compute_histogram(pb.get_pixels(), pb.get_width(), pb.get_height(),
                                         pb.get_rowstride(), pb.get_n_channels())
            except GLib.Error:
                return
            GLib.idle_add(self._histogram_ready, mine, hist)

        threading.Thread(target=work, daemon=True).start()

    def _histogram_ready(self, seq, hist):
        if seq == self._hist_seq:
            self._hist = hist
            self.hist_area.set_tooltip_text(
                "%.1f%% of the pixels are clipped to black, %.1f%% to white"
                % (hist.shadow_fraction * 100, hist.highlight_fraction * 100))
            self.hist_area.queue_draw()
            self.curve_panel.set_histogram(hist)
        return GLib.SOURCE_REMOVE

    def _draw_histogram(self, _area, cr, width, height):
        # a dark ground of its own: on the light theme's white card the overlaps, which add up to white, vanished
        r = 9
        for x, y, start in ((width - r, r, -math.pi / 2), (width - r, height - r, 0), (r, height - r, math.pi / 2), (r, r, math.pi)):
            cr.arc(x, y, r, start, start + math.pi / 2)
        cr.close_path()
        cr.set_source_rgb(0.13, 0.13, 0.14)
        cr.fill()
        hist = self._hist
        if hist is None:                       # the ground is there before the photo is, or it would flash
            return
        # a spike in the first or last bin (pure black or white) would flatten
        # everything else, so scale to the tallest of the rest
        peak = max(max(c[1:255]) for c in (hist.red, hist.green, hist.blue)) or hist.max_count
        cr.set_operator(cairo.OPERATOR_ADD)    # overlaps add up toward white, as in other editors
        for counts, rgb in ((hist.red, (0.95, 0.2, 0.2)), (hist.green, (0.2, 0.8, 0.3)),
                            (hist.blue, (0.25, 0.4, 1.0))):
            cr.move_to(0, height)
            for i, c in enumerate(counts):
                cr.line_to(i * width / 255, height - min(1.0, c / peak) * (height - 4))
            cr.line_to(width, height)
            cr.close_path()
            cr.set_source_rgba(*rgb, 0.85)
            cr.fill()
        cr.set_operator(cairo.OPERATOR_OVER)
        for x, sign, fraction, rgb in ((4, 1, hist.shadow_fraction, (0.3, 0.5, 1.0)),
                                       (width - 4, -1, hist.highlight_fraction, (1.0, 0.3, 0.3))):
            if fraction > CLIP_SHOWN:
                cr.move_to(x, 4)
                cr.line_to(x + sign * 10, 4)
                cr.line_to(x, 14)
                cr.close_path()
                cr.set_source_rgb(*rgb)
                cr.fill()

    def _export(self):
        # an edit still waiting for its delay must be in the history before export reads it
        if self._commit_id:
            GLib.source_remove(self._commit_id)
            self._commit()
        self.window.export([self.photo])

    def _show_rating(self, *_a):
        self.rating_label.set_text(rating_text(self.photo.rating, self.photo.rejected))

    def _on_key(self, _ctl, keyval, _code, state):
        focus = self.get_root().get_focus()
        if isinstance(focus, Gtk.Editable):
            if keyval != Gdk.KEY_Escape:
                return False
            self.set_focusable(True)
            return self.grab_focus()
        if keyval == Gdk.KEY_Escape and isinstance(focus, Gtk.Scale):
            self._release_focus()           # not left to the window, which would go to the list of folders
        if keyval == Gdk.KEY_Escape and self.stop_picking():
            return True
        if self.cropping and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Escape):
            self.crop_btn.set_active(False)
            return True
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        plain = not (ctrl or alt)
        if plain and keyval in (Gdk.KEY_Delete, Gdk.KEY_BackSpace) and self.spot_panel.get_mapped():
            self.spot_panel.remove_selected()
            return True                     # never on to the window, where Delete is about whole photos
        if plain and keyval in (Gdk.KEY_Delete, Gdk.KEY_BackSpace) and self.masking:
            self.local_panel.remove_selected()
            return True
        if self.cropping and plain and keyval in (Gdk.KEY_x, Gdk.KEY_X):     # X is Reject everywhere else
            self._swap_shape()
            return True
        if self.cropping and plain and keyval in (Gdk.KEY_o, Gdk.KEY_O):
            self._next_guide()
            return True
        chord = None
        if ctrl and keyval == Gdk.KEY_bracketleft:
            chord = "rotate-left"
        elif ctrl and keyval == Gdk.KEY_bracketright:
            chord = "rotate-right"
        elif ctrl and alt and keyval in (Gdk.KEY_v, Gdk.KEY_V):
            chord = "previous-settings"
        elif ctrl and shift and keyval in (Gdk.KEY_s, Gdk.KEY_S):
            chord = "sync-settings"
        elif ctrl and shift and keyval in (Gdk.KEY_e, Gdk.KEY_E):
            chord = "export-again"
        elif ctrl and not alt and keyval in (Gdk.KEY_e, Gdk.KEY_E):
            self._export()
            return True
        elif plain and keyval in (Gdk.KEY_l, Gdk.KEY_L):
            chord = "lights-out"
        if chord:
            self.window.activate_action("win." + chord, None)
            return True
        if plain and keyval in (Gdk.KEY_Home, Gdk.KEY_End, Gdk.KEY_KP_Home, Gdk.KEY_KP_End):
            n = self.window.store.get_n_items()
            if n:
                self.window.open_editor(self.window.store.get_item(0 if keyval in (Gdk.KEY_Home, Gdk.KEY_KP_Home) else n - 1))
            return True
        # rating keys work with a slider focused too: it keeps the focus after a drag
        if not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            action = action_for(chr(keyval)) if 0 < keyval < 128 else None
            if action:
                self.window.cull([self.photo], action)
                self.window.advance_after([self.photo], caps=bool(state & Gdk.ModifierType.LOCK_MASK))
                return True
        # Alt and the arrows move what the open tool has selected (crop frame, spot or mask); with Shift they size it
        # (Ctrl for fine steps). Alt+Enter places a spot in the middle, for work without a pointer
        arrows = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}
        if state & Gdk.ModifierType.ALT_MASK and self.spot_panel.placing and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            rect = self.spot_view._rect()
            if self.spot_panel.spots.add(rect[0] + rect[2] / 2, rect[1] + rect[3] / 2, rect) is not None:
                self.spot_panel.refresh()
                self.spot_view.queue_draw()
                self._spots_changed()
            return True
        if state & Gdk.ModifierType.ALT_MASK and keyval in arrows:
            move = dict(resize=bool(state & Gdk.ModifierType.SHIFT_MASK), fine=bool(state & Gdk.ModifierType.CONTROL_MASK))
            if self.cropping:
                self._checkpoint()
                self._crop_set(crop_nudge(self._crop_get(), *arrows[keyval], **move))
                self._crop_released()
                return True
            if self.spot_panel.placing:
                if self.spot_panel.spots.nudge(*arrows[keyval], **move):
                    self.spot_panel.refresh()
                    self.spot_view.queue_draw()
                    self._spots_changed()
                return True
            return self.mask_view.nudge(*arrows[keyval], resize=bool(state & Gdk.ModifierType.SHIFT_MASK),
                                        fine=bool(state & Gdk.ModifierType.CONTROL_MASK))
        if state & Gdk.ModifierType.CONTROL_MASK and keyval in (Gdk.KEY_u, Gdk.KEY_U):
            self._auto()
            return True
        # undo and redo work wherever the focus is, a slider included
        if state & Gdk.ModifierType.CONTROL_MASK and keyval in (Gdk.KEY_z, Gdk.KEY_Z, Gdk.KEY_y):
            if keyval == Gdk.KEY_y or state & Gdk.ModifierType.SHIFT_MASK:
                self.redo()
            else:
                self.undo()
            return True
        # the arrows always change the picture, a slider's focus or not (see scalekeys); only a text box keeps them
        if keyval in scalekeys.ARROWS and not isinstance(self.get_root().get_focus(), Gtk.Editable):
            return self.step_photo(keyval)
        if isinstance(self.get_root().get_focus(), (Gtk.Editable, Gtk.Scale)):
            return False
        if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.zoom_by(1)
        elif keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.zoom_by(-1)
        elif keyval in (Gdk.KEY_z, Gdk.KEY_Z):
            self.zoom_btn.set_active(not self.zoomed)
        elif keyval in (Gdk.KEY_w, Gdk.KEY_W) and not state & Gdk.ModifierType.CONTROL_MASK:
            self.wb_btn.set_active(not self.wb_btn.get_active())
        elif keyval in (Gdk.KEY_c, Gdk.KEY_C, Gdk.KEY_r, Gdk.KEY_R) and not state & Gdk.ModifierType.CONTROL_MASK:
            self.crop_btn.set_active(not self.crop_btn.get_active())
        elif keyval in (Gdk.KEY_j, Gdk.KEY_J):
            self.clip_btn.set_active(not self.clip_btn.get_active())
        elif keyval in (Gdk.KEY_i, Gdk.KEY_I):
            self.toggle_info()
        elif keyval == Gdk.KEY_F8 or (keyval == Gdk.KEY_Tab and self._focus_free()):
            self.panel_btn.set_active(not self.panel_btn.get_active())
        elif keyval in (Gdk.KEY_y, Gdk.KEY_Y) and not state & Gdk.ModifierType.CONTROL_MASK:
            self.compare_btn.set_active(not self.compare_btn.get_active())
        elif keyval == Gdk.KEY_backslash:
            self.before_btn.set_active(not self.before_btn.get_active())
        elif keyval == Gdk.KEY_Escape:
            if not self.close_tool():
                self.window.close_editor()
        elif keyval in (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down):
            self.step_photo(keyval)
        else:
            return False
        return True

    def _focus_free(self):
        """True when no control holds the focus, so Tab means "hide the panel" and not "next control"."""
        focus = self.get_root().get_focus()
        return focus is None or focus in (self, self.picture, self.scroller)

    # -- saving ---------------------------------------------------------
    def _schedule_commit(self):
        if self._commit_id:
            GLib.source_remove(self._commit_id)
        self._commit_id = GLib.timeout_add(COMMIT_DELAY_MS, self._commit)

    def _commit(self):
        self._commit_id = 0
        stack = stack_for(self.values, self.active_ops)
        locals_ = self.local_panel.adjustments
        entries = local_adj.stack(locals_)
        cstack = self._curve_stack()
        if cstack:
            cs = self.curve_panel.curves()
            self.curve_panel.active = not curve_mod.is_identity(cs["rgb"][0])
            self.curve_panel.active_channels = not all(curve_mod.is_identity(cs[c][0]) for c in curve_mod.CHANNELS[1:])
        spot_entries = self.spot_panel.spots.entries()
        if not stack and not entries and not cstack and not spot_entries:
            return GLib.SOURCE_REMOVE
        for a in locals_:
            a.commit([e for e in entries if e["multi_priority"] == a.k])
        self.local_panel.adjustments = [a for a in locals_ if not a.removed]
        stack = cstack + stack + entries + spot_entries
        self.spot_panel.spots.commit(spot_entries)
        fut = self.engine.call("render", input={"imgid": self.photo.imgid}, width=64,
                               height=64, stack=stack)
        gstack = [e for e in stack if e.get("multi_priority", 0) == 0]
        on, off = ops_in_stack(gstack), {e["operation"] for e in gstack if not e.get("enabled", True)}
        self.active_ops = (self.active_ops | on) - off
        fut.add_done_callback(lambda f, photo=self.photo: GLib.idle_add(self._saved, f, photo))
        self._auto_sync(stack)
        self._dirty_ops = set()
        return GLib.SOURCE_REMOVE

    def _saved(self, future, photo):
        """A refused save loses every change made since the last one: never in silence."""
        if future.exception() is not None:
            self.window.toast("Could not save the edit: %s" % future.exception())
        elif future.result().is_error:
            self.window.toast("Could not save the edit: %s" % future.result().text)
        self.window.photo_edited(photo, True)
        return GLib.SOURCE_REMOVE

    def _curve_stack(self):
        p = self.curve_panel
        cs = p.curves()
        entries = [curve_mod.entry(cs["rgb"][0], cs["rgb"][1], p.active),
                   curve_mod.channels_entry(cs, p.active_channels)]
        return [e for e in entries if e]

    def _curve_changed(self):
        if not self._loading:
            self._dirty_ops.add("rgbcurve")
            self._checkpoint()
        self._update_tool_dots()
        self._request_preview(self._draft_size())
        self._schedule_settle()
        self._schedule_commit()

    def _spot_panel(self):
        """The spot panel, once there is one."""
        return getattr(self, "spot_panel", None)

    def _photo_pixels(self, long_edge=320):
        """The picture on screen as small RGB rows, for choosing where AI Remove copies from; None when it is not shown yet."""
        if self._last_png is None:
            return None
        try:
            loader = GdkPixbuf.PixbufLoader()
            loader.write(self._last_png)
            loader.close()
            pb = loader.get_pixbuf()
            k = long_edge / max(pb.get_width(), pb.get_height())
            if k < 1:
                pb = pb.scale_simple(max(int(pb.get_width() * k), 1), max(int(pb.get_height() * k), 1),
                                     GdkPixbuf.InterpType.BILINEAR)
            data, n, stride = pb.get_pixels(), pb.get_n_channels(), pb.get_rowstride()
            w, h = pb.get_width(), pb.get_height()
            rows = [bytes(b for x in range(w) for b in data[y * stride + x * n:y * stride + x * n + 3]) for y in range(h)]
            return (w, h, rows)
        except GLib.Error:
            return None

    _removing = None            # while "Paint to remove" is on: the brush that is painted with, standing in for a mask

    def set_removing(self, on):
        """Paint over an object to remove it: the mask brush, on a stroke that is turned into heal spots."""
        if on == (self._removing is not None):
            return
        self.mask_view.finish()
        self._removing = None
        if on:
            self._end_compare()
            a = local_adj.Adjustment(0, local_adj.default_shape("brush"))
            a.adds_only = True                  # Alt does not erase here
            a.shape["hardness"] = 0.8
            del a.shape["px"]                   # its size is the spot size
            a.shape["size"] = self.spot_panel.spots.radius
            self._removing = a
        self.mask_view.queue_draw()
        self.spot_view.queue_draw()

    def _removal_size(self):
        """The spot size slider moved: the brush that paints a removal takes it."""
        a = self._removing
        if a is not None:
            a.shape.pop("px", None)
            a.shape["size"] = self.spot_panel.spots.radius
            self.mask_view.queue_draw()

    def _remove_painted(self):
        """The stroke was let go: heal over what it covered. One undo step; the spots stay editable."""
        a = self._removing
        shape = a.shape
        strokes = local_adj.strokes(shape)
        if not strokes:
            return
        pt = self.picture.get_paintable()
        aspect = pt.get_intrinsic_width() / max(pt.get_intrinsic_height(), 1) if pt else 1.5
        if self.spot_panel.ai.get_active():
            painted = [[[float(q[0]), float(q[1])] for q in line] for line in strokes]
            radius = local_adj.stroke_cfg(shape, 0)[0]
            shape["points"].clear()
            shape.pop("breaks", None)
            shape.pop("cfg", None)
            self.mask_view.queue_draw()
            self._ai_remove(self.photo, painted, radius)
            return
        found = ai_remove.plan_painted(strokes, local_adj.stroke_cfg(shape, 0)[0], aspect, self._photo_pixels())
        shape["points"].clear()
        shape.pop("breaks", None)
        shape.pop("cfg", None)
        self.mask_view.queue_draw()
        if not found or len(found) > spots_mod.MAX_SPOTS - len(self.spot_panel.spots.spots):
            self.window.toast("That is too much to remove at once; paint a smaller area" if not found
                              else "There are too many spots; remove some first")
            return
        self._checkpoint_now()
        self.spot_panel.spots.spots += found
        self.spot_panel.spots.selected = None
        self.spot_panel.refresh()
        self._loading = True                    # the undo step is made above
        self._spots_changed()
        self._loading = False
        self._extras_base = self._extras()

    def _ai_remove(self, photo, strokes, radius):
        """Fill in what was painted. The fill is the engine's own step, so undo swaps the edits from before back in."""
        if self.photo is not photo or self._loading:
            return
        self._flush_commit()
        if self._group_id:
            GLib.source_remove(self._group_id)
            self._group_id = 0
        self._loading = True
        before = (dict(self.values), self._extras())
        self.status.set_text("Filling in what you painted\u2026")
        kept = {}

        def keep(f):
            try:
                kept.update(f.result().json[0])
            except Exception:       # noqa: BLE001 - the fill that follows reports what is wrong
                pass

        def filled(f):
            try:
                res = f.result()
                error = res.text if res.is_error else ""
            except Exception as e:  # noqa: BLE001 - a stopped engine
                error = str(e)

            def finish():
                if not error:
                    self.window.photo_edited(photo, True)
                if self.photo is not photo:
                    return GLib.SOURCE_REMOVE
                self.status.set_text("")
                if error:
                    self._loading = False
                    if "not downloaded" in error:
                        self.subject.ask_for_remove(lambda: self._ai_remove(photo, strokes, radius))
                    else:
                        self.window.toast(error)
                    return GLib.SOURCE_REMOVE
                if "snapshot" in kept:
                    box = {"to": {"snapshot": kept["snapshot"], "history_end": kept["history_end"]}}
                    self._undo.append((before[0], ("kept", box), before[1]))
                    del self._undo[:-UNDO_LIMIT]
                    self._redo.clear()
                    self._sync_undo()
                return self._after_revert()
            GLib.idle_add(finish)
        self.engine.call("keep_history", imgids=[photo.imgid]).add_done_callback(keep)
        self.engine.call("ai_remove", imgid=photo.imgid, strokes=strokes, radius=radius).add_done_callback(filled)

    def _spots_changed(self):
        self._update_tool_dots()
        if not self._loading:
            self._checkpoint()
        self.spot_view.queue_draw()
        self._request_preview(self._draft_size())
        self._schedule_settle()
        self._schedule_commit()

    def _find_dust(self):
        photo = self.photo
        if photo is None:
            return
        self.spot_panel.find.set_sensitive(False)
        self.status.set_text("Looking for dust…")
        fut = self.engine.call("find_dust", imgid=photo.imgid, stack=self._shown_stack())

        def done(f):
            self.spot_panel.find.set_sensitive(True)
            if self.photo is not photo:
                return False
            try:
                res = f.result()
            except EngineError as e:
                self.status.set_text(str(e))
                return False
            if res.is_error:
                self.status.set_text(res.text)
                return False
            n = self.spot_panel.spots.add_found(res.json)
            self.status.set_text("%d dust spot%s healed" % (n, "" if n == 1 else "s") if n else "No dust found")
            if n:
                self.spot_panel.refresh()
                self._spots_changed()
            return False
        fut.add_done_callback(lambda f: GLib.idle_add(done, f))

    def _spot_tool_toggled(self):
        if self.spot_panel.placing:
            self._end_compare()
        self.mask_view.queue_draw()
        self.spot_view.queue_draw()

    def _matte_picture(self, a):
        """A precise selection as a surface to lay over the photo, asked of the engine once; None until it is here."""
        key = (self.photo.imgid, a.shape["matte"], a.invert)
        if key in self._mattes:
            return self._mattes[key]
        self._mattes[key] = None
        fut = self.engine.call("matte_preview", imgid=key[0], matte=key[1], invert=key[2], edge=False, size=1600)

        def arrived(f):
            try:
                res = f.result()
                if not res.is_error:
                    self._mattes[key] = cairo.ImageSurface.create_from_png(io.BytesIO(res.image_bytes))
                    self.mask_view.queue_draw()
            except (EngineError, ValueError, TypeError, cairo.Error):
                pass
            return False
        fut.add_done_callback(lambda f: GLib.idle_add(arrived, f))
        return None

    def local_panel_adjustment(self):
        """The mask to draw on the picture while Masking is open: the selected local adjustment, zoomed or not."""
        if self.cropping:
            return None
        if self._removing is not None:
            return self._removing
        if not self.masking or not hasattr(self, "local_panel") or (hasattr(self, "spot_panel") and self.spot_panel.placing):
            return None
        a = self.local_panel.selected
        return self.local_panel.paint_target() if a is not None and not a.removed else None

    def _mask_selected(self):
        self.mask_view.queue_draw()
        if hasattr(self, "masking"):
            self._send_state()

    def _mask_moved(self):
        if self._removing is None:
            self._local_changed()

    def _mask_released(self):
        if self._removing is not None:
            self._remove_painted()
            return
        self.local_panel.refresh()
        self._schedule_settle()         # the full-size picture and the save wait for the button to come up
        self._schedule_commit()

    def _brush_resized(self, a):
        if a is self._removing:            # the wheel: the spot size slider says it too
            radius = a.shape["px"] / self.mask_view._unit()
            self.spot_panel.spots.radius = min(max(radius, 0.01), 0.2)
            self.spot_panel.size.quiet = True
            self.spot_panel.size.scale.set_value(self.spot_panel.spots.radius * 100)
            self.spot_panel.size.quiet = False
            return
        self.local_panel.sync_brush(a)

    def _local_changed(self, removed=False):
        """A local adjustment was added, moved or removed: preview it and save it shortly."""
        self._update_tool_dots()
        if not self._loading:
            self._checkpoint()
        self.mask_view.queue_draw()
        self._send_state()
        self._drag_preview()            # a mouse reports far more often than pictures can be made
        if self.mask_view.dragging():
            # a full render or a save in the middle of a stroke would hold up the pictures that follow it
            for attr in ("_settle_id", "_commit_id"):
                if getattr(self, attr):
                    GLib.source_remove(getattr(self, attr))
                    setattr(self, attr, 0)
            return
        self._schedule_settle()
        self._schedule_commit()

    def _auto_sync(self, stack):
        """With auto sync on, the modules changed here are copied to the rest of the synced group."""
        others = self.window.sync_targets(self.photo)
        changed = [e for e in stack if e["operation"] in self._dirty_ops and (
            e.get("multi_priority", 0) == 0
            or (e["operation"] == "rgbcurve" and e.get("multi_priority") == curve_mod.CHANNEL_INSTANCE))]
        for other in others:
            if changed:
                self.engine.call("render", input={"imgid": other.imgid}, width=64, height=64,
                                 stack=changed).add_done_callback(
                    lambda _f, p=other: GLib.idle_add(self.window.photo_edited, p))

    def step_photo(self, keyval):
        """An arrow key: the previous or next photo. A held key flips through the photos, a little slower than the key
        repeats so the renders do not pile up. Always True: the arrows never do anything else in the editor."""
        now = GLib.get_monotonic_time()
        if now - getattr(self, "_last_step", 0) > 140000:
            self._last_step = now
            self.window.open_neighbor(self.photo, -1 if keyval in (Gdk.KEY_Left, Gdk.KEY_Up) else 1)
        return True

    def engine_gone(self):
        """The engine stopped: nothing more is sent to it, and the window says so."""
        for attr in ("_commit_id", "_settle_id"):
            if getattr(self, attr):
                GLib.source_remove(getattr(self, attr))
                setattr(self, attr, 0)
        self.spinner.set_visible(False)
        self.status.mute()      # "the engine stopped" here would only repeat the window's error

    def close(self):
        """Called when the editor leaves the window: drop handlers, save a pending edit."""
        if scalekeys.handler == self.step_photo:
            scalekeys.handler = None
        for h in self._photo_handlers:
            self.photo.disconnect(h)
        self._photo_handlers = []
        if self._state_sent is not None:
            self._state_sent = None
            self.engine.live(imgid=self.photo.imgid, state={"mask": None})
        # leaving the page must not lose an edit still waiting for its delay, or a stroke not yet let go
        self.mask_view.finish()
        if self._commit_id:
            GLib.source_remove(self._commit_id)
            self._commit()

"""The tablet companion window: switches the engine's web server on and shows where to point the tablet's browser."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import companion_state as state_mod
from .engine import EngineError


def autostart(window):
    """When the window opens: start the server if it was left on."""
    st = state_mod.load()
    if not st["on"]:
        return
    fut = window.engine.call("remote_start", **state_mod.start_args(st))

    def done(f):
        try:
            f.result()
        except EngineError:
            # the saved port is taken (another Lighthouse is running): any free one will do, the window shows which
            window.engine.call("remote_start", port=0, pin=st["pin"])
    fut.add_done_callback(done)


def qr_button(window, label=None):
    """A button for the sliders' web page as a QR code and a link: an icon-sized one in the top bar, or named in a menu."""
    btn = Gtk.Button(label=label or "QR", tooltip_text="Show a QR code and link for the sliders on a tablet or phone")
    btn.update_property([Gtk.AccessibleProperty.LABEL], ["QR code for the web sliders"])
    btn.connect("clicked", lambda _b: show(window, turn_on=True))
    return btn


def _draw_qr(area, cr, width, height, rows):
    if not rows:
        return
    n = len(rows) + 8                           # four modules of white around it, or cameras miss it
    cell = max(1, min(width, height) // n)
    x0, y0 = (width - cell * n) // 2, (height - cell * n) // 2
    cr.set_source_rgb(1, 1, 1)
    cr.rectangle(x0, y0, cell * n, cell * n)
    cr.fill()
    cr.set_source_rgb(0, 0, 0)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "1":
                cr.rectangle(x0 + (x + 4) * cell, y0 + (y + 4) * cell, cell, cell)
    cr.fill()


def show(window, turn_on=False):
    st = state_mod.load()
    dlg = Adw.Dialog(title="iPad and tablet companion", content_width=480, content_height=560)
    page = Adw.PreferencesPage()
    intro = Adw.PreferencesGroup(
        description="Use a tablet's browser as a box of sliders: move them, rate, and go back and forward, and watch the photo on this computer. "
                    "It works on an iPad Air from 2013 on. The tablet must be on the same network as this computer. "
                    "Nothing leaves your network, and only a browser that has the PIN can connect.")
    switch = Adw.SwitchRow(title="Allow a tablet to connect")
    intro.add(switch)
    page.add(intro)
    where = Adw.PreferencesGroup(title="On the tablet")
    code = {"rows": [], "link": ""}
    scan = Adw.PreferencesGroup(title="Scan with the camera", description="It opens the sliders and signs in.")
    area = Gtk.DrawingArea(content_width=220, content_height=220, halign=Gtk.Align.CENTER)
    area.update_property([Gtk.AccessibleProperty.LABEL], ["QR code of the link below"])
    area.set_draw_func(lambda a, cr, w, h: _draw_qr(a, cr, w, h, code["rows"]))
    link_row = Adw.ActionRow(title="Link", subtitle_selectable=True)
    copy_link = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"], tooltip_text="Copy the link")
    copy_link.update_property([Gtk.AccessibleProperty.LABEL], ["Copy the link"])
    copy_link.connect("clicked", lambda _b: window.get_clipboard().set(code["link"]))
    link_row.add_suffix(copy_link)
    scan.add(area)
    scan.add(link_row)
    addr = Adw.ActionRow(title="Open this address in Safari", subtitle="Starting…", subtitle_selectable=True)
    copy = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"], tooltip_text="Copy the address")
    copy.update_property([Gtk.AccessibleProperty.LABEL], ["Copy the address"])
    addr.add_suffix(copy)
    pin_row = Adw.ActionRow(title="PIN", subtitle="", subtitle_selectable=True)
    new = Gtk.Button(label="New PIN", valign=Gtk.Align.CENTER, css_classes=["flat"])
    pin_row.add_suffix(new)
    count = Adw.ActionRow(title="Connected tablets", subtitle="0")
    where.add(addr)
    where.add(pin_row)
    where.add(count)
    page.add(scan)
    page.add(where)
    note = Adw.PreferencesGroup(
        description="The connection is not encrypted, as on any home network page: use it on a network you trust. "
                    "A computer's firewall may ask to allow Lighthouse the first time.")
    page.add(note)
    view = Adw.ToolbarView(content=page)
    view.add_top_bar(Adw.HeaderBar())
    dlg.set_child(view)
    status = {"urls": [], "asked": 0}

    def show_status(res, serial):
        if serial != status["asked"]:
            return GLib.SOURCE_REMOVE           # an older answer: the switch has been moved since
        on = bool(res.get("running"))
        # following the server is not the user moving the switch: answering it would start and stop the server forever
        switch.handler_block(moved)
        switch.set_active(on)
        switch.handler_unblock(moved)
        where.set_visible(on)
        code["rows"], code["link"] = (res.get("qr") or [], res.get("link", "")) if on else ([], "")
        scan.set_visible(bool(code["rows"]))
        link_row.set_subtitle(code["link"])
        area.queue_draw()
        if on:
            status["urls"] = res.get("urls", [])
            addr.set_subtitle("\n".join(status["urls"]) or "(this computer has no network address)")
            pin_row.set_subtitle(res.get("pin", ""))
            count.set_subtitle(str(res.get("clients", 0)))
        return GLib.SOURCE_REMOVE

    def ask(tool, **args):
        status["asked"] += 1
        serial = status["asked"]
        fut = window.engine.call(tool, **args)

        def done(f):
            try:
                answer = f.result()
                if answer.is_error:
                    raise EngineError(answer.text)
                res = answer.json
            except (EngineError, ValueError) as e:
                GLib.idle_add(window.toast, "The companion could not start: %s" % e)
                GLib.idle_add(show_status, {"running": False}, serial)
                return
            GLib.idle_add(show_status, res, serial)
        fut.add_done_callback(done)

    def toggled(row, _p):
        s = state_mod.load()
        s["on"] = row.get_active()
        state_mod.save(s)
        ask("remote_start", **state_mod.start_args(s)) if s["on"] else ask("remote_stop")

    def new_pin(_b):
        s = state_mod.load()
        s["pin"] = state_mod.new_pin()
        state_mod.save(s)
        ask("remote_stop")
        GLib.timeout_add(300, lambda: ask("remote_start", **state_mod.start_args(s)) or GLib.SOURCE_REMOVE)

    moved = switch.connect("notify::active", toggled)
    new.connect("clicked", new_pin)
    copy.connect("clicked", lambda _b: window.get_clipboard().set((status["urls"] or [""])[0]))
    if turn_on and not st["on"]:
        st["on"] = True
        state_mod.save(st)
    if turn_on:
        ask("remote_start", **state_mod.start_args(st))
    else:
        ask("remote_status")
    scan.set_visible(False)
    # the number of tablets changes while the window is open
    tick = GLib.timeout_add_seconds(3, lambda: (ask("remote_status") if switch.get_active() else None) or GLib.SOURCE_CONTINUE)
    dlg.connect("closed", lambda _d: GLib.source_remove(tick))
    dlg.present(window)

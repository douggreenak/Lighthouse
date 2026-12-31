#!/usr/bin/env python3
"""The Lighthouse installer for Linux: a small window that installs, updates or removes the app for the current user.

It runs from the self-extracting .run file (see tools/make-installer.sh): the stub unpacks this script and the icon
into a temporary folder, and the app itself (the AppDir the AppImage is made from) stays in the .run file and is
unpacked straight into place, so nothing big goes through /tmp.

  install.py --self FILE --offset N --meta DIR [--silent] [--relaunch] [--text] [--uninstall]

Everything is installed under the user's home (no administrator password):
  ~/.local/share/lighthouse/app            the program and its libraries
  ~/.local/bin/lighthouse                  the command
  ~/.local/share/applications/...desktop   the application menu entry
  ~/.local/share/icons/hicolor/...         the icons
The window needs GTK 4 and libadwaita; without them (or with --silent or --text) it installs from the terminal.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tarfile

APP_ID = "io.github.douggreenak.Lighthouse"
NAVY, GOLD = "#16233a", "#f6c453"


# -- where things go -----------------------------------------------------------------------------------------------
class Paths:
    def __init__(self, home=None):
        self.home = home or os.environ.get("LIGHTHOUSE_INSTALL_HOME") or os.path.expanduser("~")
        data = None if (home or "LIGHTHOUSE_INSTALL_HOME" in os.environ) else os.environ.get("XDG_DATA_HOME")
        self.data = data or os.path.join(self.home, ".local", "share")
        self.share = os.path.join(self.data, "lighthouse")
        self.app = os.path.join(self.share, "app")
        self.bin = os.path.join(self.home, ".local", "bin", "lighthouse")
        self.launcher = os.path.join(self.app, "usr", "bin", "lighthouse")
        self.desktop = os.path.join(self.data, "applications", APP_ID + ".desktop")
        self.icons = os.path.join(self.data, "icons", "hicolor")
        self.uninstaller = os.path.join(self.share, "uninstall.py")
        self.version = os.path.join(self.share, "version")

    @property
    def installed(self):
        return os.path.isdir(self.app)


class Counted:
    """A file object that counts what is read from it, for a progress bar."""
    def __init__(self, f):
        self.f, self.n = f, 0

    def read(self, size=-1):
        b = self.f.read(size)
        self.n += len(b)
        return b


def _rm(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def refresh_caches(p):
    for cmd in (["update-desktop-database", "-q", os.path.dirname(p.desktop)],
                ["gtk-update-icon-cache", "-q", "-t", "-f", p.icons]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def desktop_entry(p, menu):
    return "\n".join([
        "[Desktop Entry]", "Name=Lighthouse", "GenericName=Photo Library and Raw Editor",
        "Comment=Organize and edit photos, raw files included", "Type=Application",
        "Categories=Graphics;Photography;", "Keywords=graphics;photography;raw;lightroom;",
        "Exec=%s %%F" % p.bin, "MimeType=image/jpeg;image/png;image/tiff;", "Terminal=false",
        "StartupNotify=true", "Icon=" + APP_ID, "StartupWMClass=" + APP_ID,
        "Actions=Uninstall;", "NoDisplay=" + ("false" if menu else "true"), "",
        "[Desktop Action Uninstall]", "Name=Uninstall Lighthouse",
        "Exec=python3 %s --uninstall" % p.uninstaller, ""])


def install(p, source, offset, meta, menu=True, progress=lambda frac, text: None):
    """Unpack the app from `source` (the .run file, at `offset`) and set up the command, menu entry and icons."""
    total = max(1, os.path.getsize(source) - offset)
    stage, old = p.app + ".new", p.app + ".old"
    for d in (stage, old):
        _rm(d)
    os.makedirs(stage)
    progress(0.0, "Unpacking Lighthouse")
    try:
        with open(source, "rb") as f:
            f.seek(offset)
            counted = Counted(f)
            with tarfile.open(fileobj=counted, mode="r|xz") as tf:
                kw = {"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}
                for member in tf:
                    tf.extract(member, stage, **kw)
                    progress(min(0.93, counted.n / total * 0.93), "Unpacking Lighthouse")
    except (tarfile.TarError, EOFError, OSError) as e:
        _rm(stage)
        raise RuntimeError("This installer is damaged or the disk is full (%s). Download it again." % e) from e
    if not os.path.isfile(os.path.join(stage, "usr", "bin", "lighthouse")):
        _rm(stage)
        raise RuntimeError("This installer is damaged: the app is missing from it. Download it again.")
    wanted = ""
    if meta and os.path.isfile(os.path.join(meta, "VERSION")):
        wanted = open(os.path.join(meta, "VERSION")).read().strip()
    found = staged_version(stage)
    if wanted and found and found != wanted:
        _rm(stage)
        raise RuntimeError("This installer is inconsistent: it is for %s but the app inside says %s. The old copy was "
                           "left as it was." % (wanted, found))
    progress(0.94, "Putting it in place")
    had = p.installed
    try:
        if had:
            os.rename(p.app, old)
        os.rename(stage, p.app)
    except OSError as e:
        if had and os.path.isdir(old) and not os.path.isdir(p.app):
            os.rename(old, p.app)               # put the old copy back: never leave the user with none
        raise RuntimeError("Could not put the new copy in place (%s). The old copy was kept." % e) from e
    _rm(old)
    os.makedirs(os.path.dirname(p.bin), exist_ok=True)
    _rm(p.bin)
    os.symlink(p.launcher, p.bin)
    progress(0.96, "Adding it to your applications")
    icons_src = os.path.join(p.app, "usr", "share", "icons", "hicolor")
    for root, _dirs, files in os.walk(icons_src):
        for name in files:
            if name.startswith(APP_ID + "."):
                dest = os.path.join(p.icons, os.path.relpath(root, icons_src))
                os.makedirs(dest, exist_ok=True)
                shutil.copy2(os.path.join(root, name), os.path.join(dest, name))
    os.makedirs(os.path.dirname(p.desktop), exist_ok=True)
    with open(p.desktop, "w") as f:
        f.write(desktop_entry(p, menu))
    here = os.path.abspath(__file__)
    if os.path.abspath(p.uninstaller) != here:
        shutil.copyfile(here, p.uninstaller)
    version = os.path.join(meta, "VERSION") if meta else ""
    if os.path.isfile(version):
        shutil.copyfile(version, p.version)
    refresh_caches(p)
    progress(1.0, "Done")


def staged_version(stage):
    """The version the unpacked app reports (its __version__), or "" when it cannot be read."""
    path = os.path.join(stage, "usr", "share", "lighthouse", "gtk", "lighthouse_gtk", "__init__.py")
    try:
        for line in open(path, encoding="utf-8"):
            if line.startswith("__version__"):
                return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return ""


def wait_for_exit(pids, timeout=90.0):
    """Wait until each process is gone (the app that is updating itself, and its engine, which is still saving the
    library): replacing the app and starting the new one under them would leave the new engine facing a locked library."""
    import time
    end = time.monotonic() + timeout
    for pid in pids:
        while time.monotonic() < end:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            except PermissionError:
                break
            try:                                # a process that has ended but not been collected yet is gone too
                with open("/proc/%d/stat" % pid) as f:
                    if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                        break
            except (OSError, IndexError):
                pass
            time.sleep(0.2)


def uninstall(p, progress=lambda frac, text: None):
    """Remove what install() put in place. The library, edits and settings in the user's folders stay."""
    progress(0.1, "Removing Lighthouse")
    if os.path.islink(p.bin) and os.path.realpath(p.bin).startswith(os.path.realpath(p.share)):
        os.remove(p.bin)
    _rm(p.desktop)
    for root, _dirs, files in os.walk(p.icons):
        for name in files:
            if name.startswith(APP_ID + "."):
                os.remove(os.path.join(root, name))
    progress(0.5, "Removing the program")
    # only what the installer and its updates put there: the folder also holds the work copies of projects that are on
    # a network share (network-libraries), which can be the only copy of an edit
    for name in ("app", "app.new", "app.old", "updates", "uninstall.py", "version", "update.log"):
        _rm(os.path.join(p.share, name))
    try:
        os.rmdir(p.share)
    except OSError:
        pass                                    # something of the user's is still in it
    refresh_caches(p)
    progress(1.0, "Done")


def start(p):
    subprocess.Popen([p.bin], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


# -- terminal mode -------------------------------------------------------------------------------------------------
def run_text(args, p, version):
    last = [None]

    def show(frac, text):
        if text != last[0]:
            print("%3d%%  %s" % (frac * 100, text), flush=True)
            last[0] = text
    try:
        if args.uninstall:
            uninstall(p, show)
            print("Lighthouse was removed. Your photos, library and edits were not touched.")
        else:
            print("Installing Lighthouse %s for %s" % (version or "", os.environ.get("USER", "you")))
            install(p, args.self, args.offset, args.meta, True, show)
            print("Lighthouse is installed. Start it from your applications menu, or run: lighthouse")
            if args.relaunch:
                start(p)
    except Exception as e:
        print("Could not finish: %s" % e, file=sys.stderr)
        if args.relaunch and p.installed and not args.uninstall:
            start(p)            # the old copy is still there: start it, and it reports that the update did not take
        return 1
    return 0


# -- the window ------------------------------------------------------------------------------------------------------
CSS = """
window.lh { background: linear-gradient(165deg, #1d2f4e 0%, #111b2e 62%, #0c1423 100%); color: #f1f3f7; }
window.lh headerbar { background: transparent; box-shadow: none; border: none; color: #f1f3f7; }
.lh-title { font-size: 38px; font-weight: 200; letter-spacing: 2px; }
.lh-tag { opacity: 0.72; font-size: 15px; }
.lh-small { opacity: 0.6; font-size: 12px; }
.lh-version { opacity: 0.5; font-size: 12px; letter-spacing: 1px; }
button.lh-go { background: #f6c453; color: #16233a; font-weight: 700; font-size: 15px; border-radius: 999px;
               padding: 11px 44px; box-shadow: 0 6px 22px rgba(246,196,83,0.28); }
button.lh-go:hover { background: #ffd36b; }
button.lh-quiet { background: transparent; color: #aab4c6; border-radius: 999px; padding: 8px 20px; }
button.lh-quiet:hover { background: rgba(255,255,255,0.08); color: #ffffff; }
progressbar.lh trough { background: rgba(255,255,255,0.12); min-height: 8px; border-radius: 999px; }
progressbar.lh progress { background: #f6c453; min-height: 8px; border-radius: 999px; }
checkbutton.lh { color: #cdd5e3; }
checkbutton.lh check:checked { background: #f6c453; color: #16233a; border-color: #f6c453; }
"""


def run_window(args, p, version):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio, GLib, Gtk, Gdk
    import threading

    class Beam(Gtk.DrawingArea):
        """The lighthouse's beam: two soft gold wedges fanning out from the icon."""
        def __init__(self):
            super().__init__(content_width=620, content_height=190)
            self.set_draw_func(self.draw)

        def draw(self, _area, cr, w, h):
            import cairo
            cx, cy = w / 2, h * 0.62
            for sign in (-1, 1):
                g = cairo.LinearGradient(cx, cy, cx + sign * w * 0.5, cy)
                g.add_color_stop_rgba(0, 0.965, 0.769, 0.325, 0.34)
                g.add_color_stop_rgba(1, 0.965, 0.769, 0.325, 0.0)
                cr.set_source(g)
                cr.move_to(cx, cy - 6)
                cr.line_to(cx + sign * w * 0.5, cy - 62)
                cr.line_to(cx + sign * w * 0.5, cy + 30)
                cr.line_to(cx, cy + 6)
                cr.close_path()
                cr.fill()

    class Win(Adw.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Lighthouse Setup", default_width=620, default_height=560,
                             resizable=False)
            self.add_css_class("lh")
            self.menu = True
            toolbar = Adw.ToolbarView()
            toolbar.add_top_bar(Adw.HeaderBar(show_title=False, decoration_layout=":close"))
            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vexpand=True)
            toolbar.set_content(self.stack)
            self.set_content(toolbar)
            self.stack.add_named(self._welcome(), "welcome")
            self.stack.add_named(self._working(), "working")
            self.done_title, self.done_text = Gtk.Label(css_classes=["lh-title"]), Gtk.Label(css_classes=["lh-tag"], wrap=True,
                                                                                            justify=Gtk.Justification.CENTER)
            self.done_open = Gtk.Button(label="Open Lighthouse", css_classes=["lh-go"], halign=Gtk.Align.CENTER)
            self.done_open.connect("clicked", lambda _b: (start(p), self.close()))
            close = Gtk.Button(label="Close", css_classes=["lh-quiet"], halign=Gtk.Align.CENTER)
            close.connect("clicked", lambda _b: self.close())
            done = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, valign=Gtk.Align.CENTER, margin_start=50,
                           margin_end=50)
            for w in (self.done_title, self.done_text, self.done_open, close):
                done.append(w)
            self.stack.add_named(done, "done")

        def _icon(self):
            path = os.path.join(args.meta or "", "icon.png")
            if os.path.isfile(path):
                img = Gtk.Image.new_from_file(path)
            else:
                img = Gtk.Image.new_from_icon_name(APP_ID)
            img.set_pixel_size(112)
            return img

        def _welcome(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER)
            hero = Gtk.Overlay(child=Beam())
            icon = self._icon()
            icon.set_halign(Gtk.Align.CENTER)
            icon.set_valign(Gtk.Align.CENTER)
            icon.set_margin_top(14)
            hero.add_overlay(icon)
            box.append(hero)
            removing = args.uninstall
            box.append(Gtk.Label(label="Lighthouse", css_classes=["lh-title"]))
            box.append(Gtk.Label(label="Remove Lighthouse from this computer?" if removing
                                 else "Photo library and raw editor", css_classes=["lh-tag"]))
            if version and not removing:
                box.append(Gtk.Label(label=("UPDATE TO " if p.installed else "VERSION ") + version, css_classes=["lh-version"]))
            self.go = Gtk.Button(label="Remove" if removing else ("Update" if p.installed else "Install"),
                                 css_classes=["lh-go"], halign=Gtk.Align.CENTER, margin_top=22)
            self.go.connect("clicked", self._begin)
            box.append(self.go)
            if not removing:
                chk = Gtk.CheckButton(label="Show Lighthouse in the applications menu", active=True,
                                      css_classes=["lh"], halign=Gtk.Align.CENTER, margin_top=6)
                chk.connect("toggled", lambda c: setattr(self, "menu", c.get_active()))
                box.append(chk)
            box.append(Gtk.Label(label=("Your photos, library and edits are not touched." if removing else
                                        "Installs for your account only. No administrator password needed."),
                                 css_classes=["lh-small"], margin_top=8))
            return box

        def _working(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, valign=Gtk.Align.CENTER, margin_start=70,
                          margin_end=70)
            self.work_title = Gtk.Label(label="Installing Lighthouse", css_classes=["lh-title"])
            self.bar = Gtk.ProgressBar(css_classes=["lh"])
            self.step = Gtk.Label(css_classes=["lh-tag"])
            for w in (self.work_title, self.bar, self.step):
                box.append(w)
            return box

        def _begin(self, _b):
            self.work_title.set_text("Removing Lighthouse" if args.uninstall else "Installing Lighthouse")
            self.stack.set_visible_child_name("working")

            def progress(frac, text):
                GLib.idle_add(lambda: (self.bar.set_fraction(frac), self.step.set_text(text), False)[-1])

            def work():
                try:
                    if args.uninstall:
                        uninstall(p, progress)
                    else:
                        install(p, args.self, args.offset, args.meta, self.menu, progress)
                    GLib.idle_add(self._finished, None)
                except Exception as e:
                    GLib.idle_add(self._finished, str(e) or type(e).__name__)
            threading.Thread(target=work, daemon=True).start()

        def _finished(self, err):
            if err:
                self.done_title.set_text("Something went wrong")
                self.done_text.set_text(err)
                self.done_open.set_visible(False)
            elif args.uninstall:
                self.done_title.set_text("Lighthouse was removed")
                self.done_text.set_text("Your photos, library and edits were not touched.")
                self.done_open.set_visible(False)
            else:
                self.done_title.set_text("Lighthouse is ready")
                self.done_text.set_text("Open it now, or find it any time in your applications menu.")
            self.stack.set_visible_child_name("done")
            return False

    class App(Adw.Application):
        def __init__(self):
            # not unique: the setup needs no session bus, and a second copy is harmless
            super().__init__(application_id=APP_ID + ".Setup", flags=Gio.ApplicationFlags.NON_UNIQUE)

        def do_activate(self):
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
            css = Gtk.CssProvider()
            css.load_from_string(CSS)
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            Win(self).present()

    return App().run([sys.argv[0]])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install, update or remove Lighthouse for the current user.")
    ap.add_argument("--self", default="", help="the .run file that holds the app")
    ap.add_argument("--offset", type=int, default=0, help="where the app starts in that file")
    ap.add_argument("--meta", default="", help="the folder the stub unpacked VERSION and icon.png into")
    ap.add_argument("--silent", action="store_true", help="install without a window")
    ap.add_argument("--text", action="store_true", help="use the terminal, not a window")
    ap.add_argument("--relaunch", action="store_true", help="start Lighthouse when done (used by in-app updates)")
    ap.add_argument("--uninstall", action="store_true", help="remove Lighthouse")
    ap.add_argument("--wait-pid", type=int, action="append", default=[], help="wait for this process to exit first")
    args = ap.parse_args(argv)
    wait_for_exit(args.wait_pid)
    p = Paths()
    version = ""
    if args.meta and os.path.isfile(os.path.join(args.meta, "VERSION")):
        version = open(os.path.join(args.meta, "VERSION")).read().strip()
    if not args.uninstall and not args.self:
        ap.error("--self is needed to install")
    if args.silent or args.text or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return run_text(args, p, version)
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw  # noqa: F401
    except (ImportError, ValueError):
        print("GTK 4 and libadwaita were not found, so this installs from the terminal.")
        return run_text(args, p, version)
    return run_window(args, p, version)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""The Linux installer: build one from a small stand-in AppDir, install it into a temporary home from the terminal, install
again over it (an update), then remove it. No window and no network; needs tar and xz.

usage: test_installer.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def sh(*cmd, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    assert r.returncode == 0, (cmd, r.stdout, r.stderr)
    return r.stdout


def main():
    with tempfile.TemporaryDirectory() as tmp:
        app = os.path.join(tmp, "AppDir")
        for d in ("usr/bin", "usr/share/icons/hicolor/256x256/apps"):
            os.makedirs(os.path.join(app, d))
        for name in ("lighthouse-engine", "lighthouse-gtk"):
            open(os.path.join(app, "usr/bin", name), "w").write("#!/bin/sh\necho engine\n")
            os.chmod(os.path.join(app, "usr/bin", name), 0o755)
        open(os.path.join(app, "AppRun"), "w").write("#!/bin/sh\necho said-on-stderr >&2\nexit 0\n")
        os.chmod(os.path.join(app, "AppRun"), 0o755)
        open(os.path.join(app, "usr/share/icons/hicolor/256x256/apps/io.github.douggreenak.Lighthouse.png"), "wb").write(b"png")
        out = os.path.join(tmp, "out")
        sh("bash", os.path.join(ROOT, "tools/make-installer.sh"), app, "7.7.7", out)
        run = os.path.join(out, "Lighthouse-7.7.7-linux-%s.run" % os.uname().machine)
        assert os.access(run, os.X_OK), os.listdir(out)

        home = os.path.join(tmp, "home")
        os.makedirs(home)
        env = dict(os.environ, LIGHTHOUSE_INSTALL_HOME=home)
        env.pop("DISPLAY", None)
        env.pop("WAYLAND_DISPLAY", None)
        log = sh(run, "--silent", env=env)
        assert "100%" in log and "Lighthouse is installed" in log, log
        share = os.path.join(home, ".local/share/lighthouse")
        cmd = os.path.join(home, ".local/bin/lighthouse")
        assert os.path.islink(cmd) and os.access(cmd, os.X_OK), "the command is linked"
        assert open(os.path.join(share, "version")).read().strip() == "7.7.7"
        desktop = open(os.path.join(home, ".local/share/applications/io.github.douggreenak.Lighthouse.desktop")).read()
        assert "Exec=%s %%F" % cmd in desktop and "Icon=io.github.douggreenak.Lighthouse" in desktop, desktop
        assert os.path.isfile(os.path.join(home, ".local/share/icons/hicolor/256x256/apps/io.github.douggreenak.Lighthouse.png"))
        assert os.path.isfile(os.path.join(share, "uninstall.py"))
        # the launcher marks the copy as installed, which is what makes the in-app update run the installer
        assert "LIGHTHOUSE_INSTALLED" in open(os.path.join(share, "app/usr/bin/lighthouse")).read()

        # a start from the menu is written down, with what was printed; this stand-in falls back or starts, either way
        state = os.path.join(tmp, "state")
        subprocess.run([cmd], env=dict(env, XDG_STATE_HOME=state), capture_output=True, timeout=60)
        started = open(os.path.join(state, "lighthouse/start.log")).read()
        # the stand-in client is no Python (an error on stderr), and the stand-in classic editor writes to stderr too
        assert "starting:" in started and ("SyntaxError" in started or "said-on-stderr" in started), started

        # the AppImage starts the GTK 4 app where the system can run it, else the classic editor, and the installed
        # copy's fallback hands the classic editor nothing but what it was given (issues 345, 375)
        image = os.path.join(tmp, "image")
        for d in ("usr/bin", "apprun-hooks", "usr/lib/libgphoto2/1", "usr/lib/libgphoto2_port/1", "fake"):
            os.makedirs(os.path.join(image, d))
        shutil.copy(os.path.join(ROOT, "packaging/AppImage/AppRun"), image)
        os.chmod(os.path.join(image, "AppRun"), 0o755)          # linuxdeploy does this when it builds the image
        open(os.path.join(image, "apprun-hooks/linuxdeploy-plugin-gtk.sh"), "w").write("export HOOKED=1\n")
        open(os.path.join(image, "usr/bin/lighthouse-gtk"), "w").write("")
        for name, body in (("usr/bin/darktable", 'echo classic "$@"'),
                           # stands in for python3: the version check answers as HAVE_ADW says, the app just says so
                           ("fake/python3", 'if [ "$1" = -c ]; then exit ${HAVE_ADW:-0}; fi\necho gtk "${HOOKED:-clean}" "$LIGHTHOUSE_ENGINE"; shift; echo "$@"')):
            open(os.path.join(image, name), "w").write("#!/bin/sh\n" + body + "\n")
            os.chmod(os.path.join(image, name), 0o755)
        aenv = dict(env, APPIMAGE="/x.AppImage", ARGV0="Lighthouse-1.0-x86_64.AppImage",
                    PATH=os.path.join(image, "fake") + ":" + env["PATH"])
        aenv.pop("HOOKED", None)
        apprun = os.path.join(image, "AppRun")
        said = sh(apprun, "a.jpg", env=aenv).split("\n")
        assert said[0] == "gtk clean %s/usr/bin/lighthouse-engine-run" % image and said[1] == "a.jpg", said
        assert sh(apprun, "darktable", "a.jpg", env=aenv).strip() == "classic a.jpg"
        assert sh(apprun, "a.jpg", env=dict(aenv, HAVE_ADW="1")).strip() == "classic a.jpg"
        # from a menu there is nobody to read what is printed, so it is written down
        state = os.path.join(tmp, "image-state")
        subprocess.run([apprun], env=dict(aenv, XDG_STATE_HOME=state), check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert "starting the AppImage" in open(os.path.join(state, "lighthouse/start.log")).read()
        del aenv["APPIMAGE"]
        assert sh(apprun, "a.jpg", env=aenv).strip() == "classic a.jpg", "as the installed launchers call it"

        # a second run is an update: the app is replaced whole, a leftover from the first is gone
        open(os.path.join(share, "app/stale-file"), "w").write("x")
        sh(run, "--silent", env=env)
        assert not os.path.exists(os.path.join(share, "app/stale-file")), "an update replaces the app"
        assert not os.path.exists(os.path.join(share, "app.new")) and not os.path.exists(os.path.join(share, "app.old"))

        # a damaged installer says so and leaves the installed copy alone
        bad = os.path.join(tmp, "bad.run")
        data = open(run, "rb").read()
        open(bad, "wb").write(data[:len(data) // 2])
        os.chmod(bad, 0o755)
        r = subprocess.run([bad, "--silent"], capture_output=True, text=True, env=env)
        assert r.returncode != 0 and os.path.isdir(os.path.join(share, "app")), r.stderr
        assert not os.path.exists(os.path.join(share, "app.new")), "a failed install cleans up after itself"

        # an installer whose app reports another version than the installer says is refused, the installed copy kept
        mism = os.path.join(tmp, "mism")
        os.makedirs(os.path.join(app, "usr/share/lighthouse/gtk/lighthouse_gtk"))
        open(os.path.join(app, "usr/share/lighthouse/gtk/lighthouse_gtk/__init__.py"), "w").write('__version__ = "9.9.9"\n')
        sh("bash", os.path.join(ROOT, "tools/make-installer.sh"), app, "7.7.8", mism)
        r = subprocess.run([os.path.join(mism, "Lighthouse-7.7.8-linux-%s.run" % os.uname().machine), "--silent"],
                           capture_output=True, text=True, env=env)
        assert r.returncode != 0 and "inconsistent" in r.stderr, (r.stdout, r.stderr)
        assert open(os.path.join(share, "version")).read().strip() == "7.7.7" and os.path.isdir(os.path.join(share, "app"))
        # --wait-pid holds the install until that process is gone
        import time
        sleeper = subprocess.Popen(["sleep", "2"])
        t0 = time.monotonic()
        sh(run, "--silent", "--wait-pid", str(sleeper.pid), env=env)
        sleeper.wait()
        assert time.monotonic() - t0 >= 1.5, "the installer did not wait for the process"

        # the work copy of a project on a network share may hold edits found nowhere else: it outlives an uninstall
        work = os.path.join(share, "network-libraries", "trip-0123.library")
        os.makedirs(work)
        open(os.path.join(work, "library.db"), "w").write("edits")
        sh("python3", os.path.join(share, "uninstall.py"), "--uninstall", "--silent", env=env)
        assert open(os.path.join(work, "library.db")).read() == "edits"
        assert os.listdir(share) == ["network-libraries"], os.listdir(share)
        assert not os.path.lexists(cmd)

        # with nothing of the user's in it, the folder goes too
        shutil.rmtree(share)
        sh(run, "--silent", env=env)
        sh("python3", os.path.join(share, "uninstall.py"), "--uninstall", "--silent", env=env)
        assert not os.path.exists(share) and not os.path.lexists(cmd)
        assert not os.path.exists(os.path.join(home, ".local/share/applications/io.github.douggreenak.Lighthouse.desktop"))
    print("installer ok")


main()

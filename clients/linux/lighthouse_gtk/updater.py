"""In-app updates from the project's GitHub releases (no browser): check, download, then replace the AppImage or run the
installer over the installed copy.

Pure Python and no GTK, so it is tested in CI. The version is __version__, which the release workflow stamps from the tag.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import tempfile
import urllib.error
import urllib.request

from . import __version__

API = "https://api.github.com/repos/douggreenak/Lighthouse/releases?per_page=20"


def parse_tag(tag):
    """'v0.5.0' or '0.5.0-rc1' -> (0, 5, 0); None when it is not a version."""
    m = re.match(r"^[vV]?(\d+)\.(\d+)(?:\.(\d+))?", tag or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def installed_dir():
    """The folder the installer put this copy in (its launcher sets LIGHTHOUSE_INSTALLED), or None."""
    p = os.environ.get("LIGHTHOUSE_INSTALLED")
    return p if p and os.path.isdir(p) else None


def asset_suffix():
    arch = "aarch64" if platform.machine() in ("aarch64", "arm64") else "x86_64"
    # an installed copy updates by running the newer installer over itself; a bare AppImage replaces itself
    return "-%s.run" % arch if installed_dir() else "-%s.AppImage" % arch


def parse_release(data, suffix=None):
    """GitHub's latest-release JSON -> dict(tag, version, notes, name, url, size, sha256), or None without a package."""
    suffix = suffix or asset_suffix()
    version = parse_tag(data.get("tag_name"))
    if version is None:
        return None
    for a in data.get("assets", []):
        if a.get("name", "").endswith(suffix):
            digest = a.get("digest") or ""
            return {"tag": data["tag_name"], "version": version, "notes": data.get("body") or "",
                    "name": a["name"], "url": a["browser_download_url"], "size": a["size"],
                    "sha256": digest[7:] if digest.startswith("sha256:") else None}
    return None


_HEADERS = {"User-Agent": "Lighthouse-updater", "Accept": "application/vnd.github+json"}
_PY_FETCH = ("import sys,urllib.request as u;"
             "r=u.urlopen(u.Request(sys.argv[1],headers={'User-Agent':'Lighthouse-updater','Accept':'application/vnd.github+json'}),timeout=60);"
             "import shutil;shutil.copyfileobj(r,sys.stdout.buffer)")


class _Pipe:
    """A child process's output with the bits of a urllib response the updater uses (read, headers, close)."""

    def __init__(self, proc):
        self.proc, self.headers = proc, {}

    def read(self, n=-1):
        data = self.proc.stdout.read(n)
        if not data and n != 0:
            self.proc.wait()
            if self.proc.returncode:
                raise OSError("the download program stopped with status %d" % self.proc.returncode)
        return data

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        self.close()

    def close(self):
        try:
            self.proc.stdout.close()
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait()
        except OSError:
            pass


def _open_child(url):
    """Fetch in a child process with the AppImage's library paths removed. Inside the AppImage the bundled libcrypto can
    be older than the one the system Python's ssl module needs, so `import ssl` fails there and no update was ever found."""
    import subprocess
    env = clean_env(os.environ, os.environ.get("APPDIR", ""))
    env.pop("LD_LIBRARY_PATH", None)
    env.pop("LD_PRELOAD", None)
    tries = []
    if shutil.which("curl"):
        tries.append(["curl", "-fsSL", "--max-time", "600", "-A", _HEADERS["User-Agent"], "-H", "Accept: " + _HEADERS["Accept"], url])
    tries.append(["/usr/bin/env", "python3", "-I", "-c", _PY_FETCH, url])
    err = "no way to reach GitHub"
    for cmd in tries:
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, stdin=subprocess.DEVNULL)
        except OSError as e:
            err = str(e)
            continue
        head = proc.stdout.peek(1) if hasattr(proc.stdout, "peek") else b"x"
        if head or proc.poll() is None:
            return _Pipe(proc)
        err = "%s stopped with status %s" % (cmd[0], proc.returncode)
    raise OSError(err)


def _open(url):
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        return urllib.request.urlopen(req, timeout=60)
    except (ImportError, urllib.error.URLError, ssl_errors()) as e:
        # a missing or unusable ssl module (not a plain HTTP error such as 404 or a rate limit) is worth a second way in
        if isinstance(e, urllib.error.HTTPError):
            raise
        return _open_child(url)


def ssl_errors():
    try:
        import ssl
        return ssl.SSLError
    except ImportError:
        return ImportError


def newest_release(data, suffix=None):
    """The newest published release that has a package for this computer, from GitHub's list of releases (or one release).
    The newest by version, not by date, and one still missing this platform's package (the others are uploaded a little
    later) is passed over, so a half-finished release can neither hide a good one nor offer an update that cannot be had."""
    items = data if isinstance(data, list) else [data]
    best = None
    for item in items:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        rel = parse_release(item, suffix)
        if rel and rel["size"] > 0 and (best is None or rel["version"] > best["version"]):
            best = rel
    return best


def check(current=None, api=None):
    """The newer release, or None when this build is current. Raises OSError when GitHub cannot be reached."""
    api = api or os.environ.get("LIGHTHOUSE_UPDATE_URL") or API
    current = parse_tag(current or __version__)
    with _open(api) as r:
        rel = newest_release(json.load(r))
    return rel if rel and rel["version"] > current else None


# -- did the last update take? ---------------------------------------------------------------------------------------
def state_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "lighthouse")


def _pending_path():
    return os.path.join(state_dir(), "update-pending.json")


def update_log():
    """The installer's log (an installed copy only): what it printed while replacing the app."""
    d = installed_dir()
    return os.path.join(d, "update.log") if d else None


def mark_pending(rel, current=None):
    """Written just before the app hands over to the installer; read by the next start to see whether it worked."""
    os.makedirs(state_dir(), exist_ok=True)
    with open(_pending_path(), "w") as f:
        json.dump({"to": rel["tag"], "from": current or __version__}, f)


def clear_downloads():
    """An installed copy keeps what it downloaded to update itself; once it runs again, that is only taking room."""
    d = installed_dir()
    folder = os.path.join(d, "updates") if d else ""
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass


def finish_pending(current=None):
    """On start: None when no update was in progress, ("ok", text) when this is the version that was being installed (or a
    newer one), ("failed", text) when the update did not take effect (still the old version). Clears the record."""
    path = _pending_path()
    try:
        with open(path) as f:
            rec = json.load(f)
        os.remove(path)
    except (OSError, ValueError):
        return None
    want, have = parse_tag(rec.get("to")), parse_tag(current or __version__)
    if want is None or have is None:
        return None
    if have >= want:
        return ("ok", "Updated to Lighthouse %s." % ".".join(map(str, have)))
    tail = ""
    log = update_log()
    if log and os.path.isfile(log):
        try:
            with open(log, errors="replace") as f:
                tail = "".join(f.readlines()[-12:]).strip()
        except OSError:
            pass
    text = "The update to %s did not take effect: this is still %s." % (rec["to"], ".".join(map(str, have)))
    return ("failed", text + ("\n\nWhat the installer said:\n" + tail if tail else "\n\nThe installer left no message."))


def verify(path, rel):
    if os.path.getsize(path) != rel["size"]:
        return False
    if not rel["sha256"]:
        return True
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest().lower() == rel["sha256"].lower()


def download(rel, dest_dir, progress=None, cancelled=lambda: False):
    """Fetch the package into dest_dir and check it. progress(fraction) is called as it arrives."""
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, rel["name"] + ".part")
    done = 0
    try:
        with _open(rel["url"]) as r, open(path, "wb") as out:
            total = int(r.headers.get("Content-Length") or rel["size"])
            while True:
                if cancelled():
                    raise InterruptedError("cancelled")
                block = r.read(1 << 20)
                if not block:
                    break
                out.write(block)
                done += len(block)
                if progress and total:
                    progress(done / total)
    except BaseException:
        # a dropped connection or a full disk must not leave a part-file of a couple of hundred MB behind
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    if not verify(path, rel):
        os.remove(path)
        raise ValueError("The download does not match the checksum GitHub published. It was discarded.")
    return path


def target_appimage():
    """The AppImage file this process runs from, or None (a source or distro install cannot update itself)."""
    p = os.environ.get("APPIMAGE")
    return p if p and os.path.isfile(p) else None


def install(path, target):
    """Replace the running AppImage with the downloaded one (an atomic rename on the same filesystem)."""
    staged = target + ".new"
    shutil.copyfile(path, staged)
    os.chmod(staged, 0o755)
    os.replace(staged, target)
    os.remove(path)


def clean_env(environ, appdir):
    """The environment without what the running AppImage set up: the new one gets its own mount, and paths into the old
    mount (library, schema and plugin paths) would send it to files that are gone."""
    env = {}
    for k, v in environ.items():
        if k in ("APPDIR", "ARGV0", "OWD"):
            continue
        if appdir and appdir in v:
            keep = [part for part in v.split(os.pathsep) if appdir not in part]
            if not keep:
                continue
            v = os.pathsep.join(keep)
        env[k] = v
    return env


def restart(target):
    """Start the new AppImage after this process has gone (it waits a moment for the old mount to be released), then exit."""
    import subprocess
    env = clean_env(os.environ, os.environ.get("APPDIR", ""))
    subprocess.Popen(["sh", "-c", 'sleep 1; exec "$0"', target], env=env, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os._exit(0)


def run_installer(path, wait_pids=()):
    """Start the downloaded installer without a window (it waits for this process and the engine to exit, replaces the
    installed copy and starts the new one), then exit. Its output goes to update.log in the install folder."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if k != "LIGHTHOUSE_INSTALLED"}
    log = update_log() or os.devnull
    waits = " ".join("--wait-pid %d" % int(p) for p in (os.getpid(), *wait_pids))
    subprocess.Popen(["sh", "-c", 'sleep 1; echo "--- $(date)" >> "$1"; exec sh "$0" --silent --relaunch %s >> "$1" 2>&1' % waits,
                      path, log], env=env, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os._exit(0)


def plain_notes(text, limit=900):
    """Release notes for a dialog: markdown made readable, and cut where the install steps start (the user is already
    running the app)."""
    import re
    out, blank = [], True
    for line in (text or "").replace("\r", "").split("\n"):
        s = line.strip()
        if re.match(r"#{1,6}\s*(install|how to install)", s, re.I):
            break
        s = re.sub(r"^#{1,6}\s*", "", s)
        if s.lower() == "what's new":
            continue
        s = re.sub(r"^[-*]\s+", "\u2022 ", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
        s = re.sub(r"`([^`]*)`", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
        if not s:
            if not blank:
                out.append("")
            blank = True
            continue
        # an indented line is the rest of the item above
        if line.startswith(" ") and not blank and not s.startswith("\u2022"):
            out[-1] += " " + s
            continue
        out.append(s)
        blank = False
    r = "\n".join(out).strip()
    return r if len(r) <= limit else r[:limit].rsplit(" ", 1)[0] + "\u2026"

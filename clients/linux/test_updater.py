#!/usr/bin/env python3
"""Updater: release JSON, version order, download from a local server with a checksum, AppImage swap (no GTK, no network)."""
import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import updater  # noqa: E402

BODY = b"new appimage bytes" * 1000


def main():
    assert updater.parse_tag("v0.10.2") == (0, 10, 2) and updater.parse_tag("0.5-rc1") == (0, 5, 0)
    assert updater.parse_tag("nightly") is None and (0, 10, 0) > (0, 9, 0)

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            port = self.server.server_address[1]
            if self.path == "/latest":
                data = {"tag_name": "v9.0.0", "body": "notes", "assets": [
                    {"name": "Lighthouse-9.0.0-arm64.dmg", "size": 1, "browser_download_url": "x"},
                    {"name": "Lighthouse-9.0.0-x86_64.AppImage", "size": len(BODY),
                     "browser_download_url": "http://127.0.0.1:%d/pkg" % port,
                     "digest": "sha256:" + hashlib.sha256(BODY).hexdigest()}]}
                out = json.dumps(data).encode()
            else:
                out = BODY
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = "http://127.0.0.1:%d/latest" % srv.server_address[1]
    rel = updater.check("0.4.0", api)
    assert rel and rel["version"] == (9, 0, 0) and rel["name"].endswith(".AppImage"), rel
    assert updater.check("9.0.0", api) is None, "current build needs no update"
    with tempfile.TemporaryDirectory() as tmp:
        seen = []
        path = updater.download(rel, tmp, seen.append)
        assert seen and seen[-1] == 1.0 and open(path, "rb").read() == BODY
        target = os.path.join(tmp, "Lighthouse.AppImage")
        open(target, "wb").write(b"old")
        updater.install(path, target)
        assert open(target, "rb").read() == BODY and os.access(target, os.X_OK) and not os.path.exists(path)
        bad = dict(rel, sha256="0" * 64)
        try:
            updater.download(bad, tmp)
            raise SystemExit("a wrong checksum must be refused")
        except ValueError:
            assert not os.listdir(tmp) or all(not f.endswith(".part") for f in os.listdir(tmp))
    srv.shutdown()
    print("updater ok")


def test_clean_env():
    from lighthouse_gtk.updater import clean_env
    env = clean_env({"APPDIR": "/tmp/.mount_x", "ARGV0": "a", "HOME": "/h", "LD_LIBRARY_PATH": "/tmp/.mount_x/usr/lib:/usr/lib",
                     "GI_TYPELIB_PATH": "/tmp/.mount_x/usr/lib/girepository"}, "/tmp/.mount_x")
    assert env == {"HOME": "/h", "LD_LIBRARY_PATH": "/usr/lib"}, env
    print("clean_env ok")


def test_installed_copy():
    """A copy the installer put in place (its launcher sets LIGHTHOUSE_INSTALLED) takes the installer from a release."""
    data = {"tag_name": "v9.0.0", "assets": [
        {"name": "Lighthouse-9.0.0-x86_64.AppImage", "size": 1, "browser_download_url": "a"},
        {"name": "Lighthouse-9.0.0-linux-x86_64.run", "size": 2, "browser_download_url": "b"}]}
    old = os.environ.pop("LIGHTHOUSE_INSTALLED", None)
    try:
        assert updater.parse_release(data)["name"].endswith(".AppImage")
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["LIGHTHOUSE_INSTALLED"] = tmp
            assert updater.installed_dir() == tmp
            assert updater.parse_release(data)["name"].endswith("-x86_64.run")
    finally:
        os.environ.pop("LIGHTHOUSE_INSTALLED", None)
        if old:
            os.environ["LIGHTHOUSE_INSTALLED"] = old
    print("installed copy ok")


def test_plain_notes():
    n = updater.plain_notes("## What's new\n\n- A **bold** `thing` [link](http://x)\n- Two\n\n\n## Install\n\nstep 1")
    assert n == "\u2022 A bold thing link\n\u2022 Two", repr(n)
    assert "Install" not in n and "#" not in n
    assert updater.plain_notes("- one\n  wrapped\n- two") == "\u2022 one wrapped\n\u2022 two"
    assert len(updater.plain_notes("word " * 500)) <= 901
    print("plain notes ok")


def test_failed_download_leaves_nothing():
    """A connection that drops half way raises and removes its part-file."""
    import socket
    import threading
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def serve():
        c, _ = srv.accept()
        c.recv(4096)
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 5000000\r\n\r\n" + b"x" * 1000)
        c.close()
    threading.Thread(target=serve, daemon=True).start()
    rel = {"name": "a.AppImage", "url": "http://127.0.0.1:%d/a" % srv.getsockname()[1], "size": 5000000, "sha256": None}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            updater.download(rel, tmp)
            raise AssertionError("a short download must raise")
        except OSError:
            pass
        except Exception:                      # http.client.IncompleteRead is not an OSError
            pass
        assert os.listdir(tmp) == [], os.listdir(tmp)
    srv.close()
    print("failed download ok")


def test_without_ssl_module():
    """Inside the AppImage the system Python can fail to import ssl; the check then goes through a child process."""
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"tag_name": "v9.0.0", "body": "n", "assets": [
                {"name": "Lighthouse-9.0.0-x86_64.AppImage", "size": 5, "browser_download_url": "http://x/a"}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    real = updater.urllib.request.urlopen

    def no_ssl(*a, **k):
        raise ImportError("ssl unavailable")
    updater.urllib.request.urlopen = no_ssl
    try:
        rel = updater.check("1.0.0", api="http://127.0.0.1:%d/" % srv.server_port)
    finally:
        updater.urllib.request.urlopen = real
        srv.shutdown()
    assert rel and rel["tag"] == "v9.0.0", rel
    print("no-ssl fallback ok")


def test_newest_release_and_pending():
    """The newest release with a package for this computer wins, whatever order GitHub lists them in and even when
    the very newest is still missing its package; and the next start can tell whether an update took."""
    def rel(tag, *names, **extra):
        d = {"tag_name": tag, "body": "", "assets": [{"name": n, "size": 5, "browser_download_url": "u/" + n} for n in names]}
        d.update(extra)
        return d
    lst = [rel("v1.0.44", "Lighthouse-1.0.44-macos.dmg"),                       # no Linux package yet
           rel("v1.0.43", "Lighthouse-1.0.43-x86_64.AppImage"),
           rel("v1.0.45", "Lighthouse-1.0.45-x86_64.AppImage", draft=True),
           rel("v1.0.46", "Lighthouse-1.0.46-x86_64.AppImage", prerelease=True),
           rel("v1.0.9", "Lighthouse-1.0.9-x86_64.AppImage")]
    best = updater.newest_release(lst, "-x86_64.AppImage")
    assert best["tag"] == "v1.0.43", best
    assert updater.newest_release([lst[0]], "-x86_64.AppImage") is None
    assert updater.newest_release(lst[1], "-x86_64.AppImage")["tag"] == "v1.0.43", "a single release object works too"
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["XDG_CONFIG_HOME"] = tmp
        assert updater.finish_pending("1.0.1") is None
        updater.mark_pending(best, "1.0.40")
        kind, text = updater.finish_pending("1.0.43")
        assert kind == "ok" and "1.0.43" in text, (kind, text)
        assert updater.finish_pending("1.0.43") is None, "the record is cleared once read"
        updater.mark_pending(best, "1.0.40")
        kind, text = updater.finish_pending("1.0.40")
        assert kind == "failed" and "still 1.0.40" in text, (kind, text)
        del os.environ["XDG_CONFIG_HOME"]
    print("newest release and pending ok")


if __name__ == "__main__":
    main()
    test_newest_release_and_pending()
    test_clean_env()
    test_installed_copy()
    test_plain_notes()
    test_failed_download_leaves_nothing()
    test_without_ssl_module()

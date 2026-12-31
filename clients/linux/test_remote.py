#!/usr/bin/env python3
"""The companion web page: a tablet's browser as a remote control. Checks, with a real engine:
 - the page and its scripts are plain ES5 and old-Safari CSS (an iPad Air 1 runs Safari 12) and the slider table is the apps' own,
 - sign-in with a PIN, wrong PINs, only the allowed tools, files that are not the page's are not served,
 - thumbnails, edits and ratings through the HTTP interface, and the app is told what changed; no pictures of edits,
 - slider values travel on a connection that stays open, and the files that make the page an installable web app,
 - in a real browser (Chromium, a 1024x768 touch tablet) a slider drag, a slider's reset, next photo, a star and Undo all reach the engine,
   and the page signs itself back in after the server restarts.

usage: test_remote.py ENGINE_BINARY IMAGE
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tmpclean  # noqa: F401
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
WEB = os.path.join(ROOT, "data", "remote")
from lighthouse_gtk.engine import Engine  # noqa: E402

fails = []


def check(cond, what):
    if not cond:
        fails.append(what)
        print("FAIL", what)


# -- 1. old Safari: the files themselves ---------------------------------------------------------------------------
js = {n: open(os.path.join(WEB, n)).read() for n in ("remote.js", "sliders.js")}
css = open(os.path.join(WEB, "remote.css")).read()
html = open(os.path.join(WEB, "index.html")).read()
code = {n: re.sub(r"/\*.*?\*/|//[^\n]*", "", t, flags=re.S) for n, t in js.items()}   # comments may name what is banned
for n, t in code.items():
    for bad, why in ((r"=>", "arrow function"), (r"\blet\b", "let"), (r"\bconst\b", "const"), (r"`", "template string"),
                     (r"\?\.", "optional chaining"), (r"\?\?", "nullish coalescing"), (r"\bfetch\(", "fetch"), (r"\bPromise\b", "Promise"),
                     (r"\basync\b|\bawait\b", "async"), (r"\bclass\s+\w", "class"), (r"\.\.\.", "spread"), (r"\.includes\(", "includes"),
                     (r"Object\.(assign|entries|values|fromEntries)", "Object.*"), (r"Array\.from|\.find\(|\.findIndex\(|\.flat\(", "newer Array"),
                     (r"\.(startsWith|endsWith|padStart|padEnd|repeat)\(", "newer String"), (r"\bPointerEvent\b|pointerdown|pointermove", "pointer events"),
                     (r"ResizeObserver|IntersectionObserver", "observers"), (r"\.closest\(", "closest")):
        check(not re.search(bad, t), "%s uses %s, which Safari 12 may not have" % (n, why))
for bad, why in ((r"\bgap\s*:", "flex gap"), (r"\binset\s*:", "inset"), (r"aspect-ratio", "aspect-ratio"), (r"var\(--", "custom properties"),
                 (r"\b(clamp|min|max)\(", "min/max/clamp"), (r":is\(|:where\(|:focus-visible", "newer selectors"), (r"backdrop-filter", "backdrop-filter")):
    check(not re.search(bad, re.sub(r"/\*.*?\*/", "", css, flags=re.S)), "remote.css uses %s" % why)
check("script src=\"/web/" in html and "<script type=\"module\"" not in html, "page loads plain scripts")
node = shutil.which("node")
if node:
    for n in js:
        r = subprocess.run([node, "--check", os.path.join(WEB, n)], capture_output=True, text=True)
        check(r.returncode == 0, "node --check %s: %s" % (n, r.stderr[:200]))
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "gen_remote_sliders.py"), "--check"])
check(r.returncode == 0, "data/remote/sliders.js is out of date: run tools/gen_remote_sliders.py")
print("files ok" if not fails else "files FAILED")

# -- 2. the server ----------------------------------------------------------------------------------------------------
base = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(base + "/photos")
for n in range(3):
    shutil.copy(sys.argv[2], "%s/photos/p%d.jpg" % (base, n))
eng = Engine(base + "/cfg", sys.argv[1])
changes = []
eng.on_change = lambda what, imgids: changes.append((list(what), list(imgids or [])))
eng.call("import_images", folder=base + "/photos").result(120)
ids = sorted(i["imgid"] for i in eng.call("list_images").result(30).json)

check(not eng.call("remote_status").result(10).json["running"], "off until asked")
st = eng.call("remote_start", port=0, pin="4242").result(10).json
check(st["running"] and st["pin"] == "4242" and st["port"] > 0 and st["urls"], "remote_start answers with port, PIN and addresses")
with tempfile.TemporaryDirectory() as other:
    second = Engine(other, sys.argv[1])
    try:
        st3 = second.call("remote_start", port=st["port"], pin="4242").result(10).json
        check(st3["running"] and st3["port"] not in (0, st["port"]), "a port in use is swapped for a free one")
    finally:
        second.close()
st2 = eng.call("remote_start", port=0).result(10).json
check(st2["port"] == st["port"], "starting twice keeps the running server")
URL = "http://127.0.0.1:%d" % st["port"]


def http(method, path, body=None, tok=None, raw=False, headers=None):
    req = urllib.request.Request(URL + path, data=None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode()), method=method)
    if tok:
        req.add_header("X-Token", tok)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        r = urllib.request.urlopen(req, timeout=60)
        d = r.read()
        return r.status, (d if raw else d.decode()), r.headers
    except urllib.error.HTTPError as x:
        return x.code, x.read().decode(), x.headers


check(http("GET", "/")[0] == 200 and "Lighthouse" in http("GET", "/")[1], "the page is served")
for f in ("remote.js", "remote.css", "sliders.js", "manifest.webmanifest"):
    check(http("GET", "/web/" + f)[0] == 200, f + " is served")
check(http("GET", "/sw.js")[0] == 200, "the service worker is served from the root")
manifest = json.loads(http("GET", "/web/manifest.webmanifest")[1])
check(manifest["display"] == "standalone" and manifest["start_url"] == "/", "the manifest makes it open like an app")
for icon in [i["src"] for i in manifest["icons"]] + ["/web/icon-180.png"]:
    c, d, h = http("GET", icon, raw=True)
    check(c == 200 and d[:4] == b"\x89PNG" and h.get("Content-Type") == "image/png", "icon " + icon)
for bad in ("/web/../../etc/passwd", "/web/..%2f..%2fetc%2fpasswd", "/web/.hidden", "/web/a/b", "/web/%2e%2e/x", "/etc/passwd", "/web/index.html%00.js"):
    check(http("GET", bad)[0] == 404, "not served: " + bad)
check(http("GET", "/api/status")[0] == 401, "API needs a token")
check(http("POST", "/api/call", {"name": "list_images"}, tok="nope")[0] == 401, "a wrong token is refused")
check(http("POST", "/api/login", {"pin": "1111"})[0] == 401, "a wrong PIN is refused")
code, text, _ = http("POST", "/api/login", {"pin": "4242"})
check(code == 200, "the PIN signs in")
tok = json.loads(text)["token"]
check(len(tok) == 32, "token is 128 bits")
check(http("GET", "/api/status", tok=tok)[0] == 200, "token works")
check(http("GET", "/api/status?t=" + tok)[0] == 200, "token in the address works (for pictures)")

imgs = json.loads(http("POST", "/api/call", {"name": "list_images"}, tok)[1])["data"]
check(len(imgs) == 3, "list_images through HTTP")
rolls = json.loads(http("POST", "/api/call", {"name": "list_film_rolls"}, tok)[1])["data"]
check(rolls and rolls[0]["images"] == 3, "list_film_rolls through HTTP")
for tool in ("export_images", "import_images", "backup_library", "get_conf", "relink_film_roll", "remote_stop", "remote_start", "render", "write_sidecars", "nonsense"):
    check(http("POST", "/api/call", {"name": tool, "arguments": {}}, tok)[0] == 403, "tool not allowed from a browser: " + tool)
for body in (None, b"{", b"[]", b"null", b"\xff\xfe", json.dumps({"name": 5}).encode()):
    c = http("POST", "/api/call", body, tok)[0]
    check(c in (400, 403), "bad body %r answered %s" % (body, c))
check(http("POST", "/api/call", {"name": "get_history", "arguments": {"imgid": 99999}}, tok)[0] == 200, "unknown photo is an answer, not a hang")
c, d, h = http("GET", "/api/thumb?id=%d&size=200&t=%s" % (ids[0], tok), raw=True)
check(c == 200 and d[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1"), "thumbnail is a picture")
check(http("GET", "/api/thumb?id=99999&size=200&t=" + tok)[0] == 400, "thumbnail of a missing photo is an error")
check(http("POST", "/api/preview", {"imgid": ids[0], "size": 500, "stack": []}, tok)[0] == 404, "no pictures of edits for the browser")

# slider values share one connection; everything else closes its own
from http.client import HTTPConnection
kept = HTTPConnection("127.0.0.1", st["port"], timeout=30)


def on_kept(method, path, body=None):
    kept.request(method, path, None if body is None else json.dumps(body), {"X-Token": tok})
    r = kept.getresponse()
    r.read()
    return r.status, r.headers.get("Connection")


check(on_kept("POST", "/api/live", {"imgid": ids[0], "values": {}}) == (200, "keep-alive"), "a slider value leaves the connection open")
sock = kept.sock
t0 = time.time()
answers = [on_kept("POST", "/api/live", {"imgid": ids[0], "values": {"exposure.exposure": i / 100}}) for i in range(50)]
check(all(a == (200, "keep-alive") for a in answers) and kept.sock is sock and time.time() - t0 < 2,
      "fifty values on one connection (%.2f s)" % (time.time() - t0))
check(on_kept("GET", "/api/status") == (200, "close"), "the kept connection can carry another question, which closes it")
kept.close()
try:
    unsigned = http("POST", "/api/login", b"{" + b" " * 100000)[0]
except OSError:
    unsigned = 400      # closed before all of it was sent
check(unsigned == 400, "a large body is refused before sign-in (%s)" % unsigned)

changes.clear()
check(json.loads(http("POST", "/api/call", {"name": "set_rating", "arguments": {"imgids": [ids[1]], "rating": 4}}, tok)[1])["isError"] is False, "rating through HTTP")
time.sleep(0.5)
check(any("ratings" in w or "images" in w for w, _i in changes), "the app is told about a rating made on the tablet: %r" % changes)
check([i for i in eng.call("list_images").result(30).json if i["imgid"] == ids[1]][0]["rating"] == 4, "the rating is in the library")
http("POST", "/api/call", {"name": "commit_edit", "arguments": {"imgid": ids[2], "stack": [{"operation": "exposure", "params": {"exposure": 0.8}}]}}, tok)
hist = eng.call("get_history", imgid=ids[2]).result(30).json
ex = [x for x in hist if x["operation"] == "exposure"]
check(ex and abs(ex[-1]["fields"]["exposure"] - 0.8) < 1e-4, "an edit through HTTP is in the history")

# live values: what moves on one side is at the other at once, without being saved
lives = []
eng.on_live = lives.append
http("POST", "/api/live", {"imgid": ids[0], "values": {"exposure.exposure": 1.25}}, tok)
for _ in range(100):
    if lives:
        break
    time.sleep(0.01)
check(lives and lives[0]["values"] == {"exposure.exposure": 1.25}, "a tablet's slider reaches the app: %r" % lives)
first = json.loads(http("GET", "/api/live?since=0&db=-1", tok=tok)[1])
asked = {}


def ask():
    asked["answer"] = json.loads(http("GET", "/api/live?since=%d&db=%d" % (first["serial"], first["db_version"]), tok=tok)[1])
    asked["at"] = time.time()


import threading
waiter = threading.Thread(target=ask)
waiter.start()
time.sleep(0.5)
check(waiter.is_alive(), "nothing new: the question is held")
sent_at = time.time()
eng.live(imgid=ids[0], values={"exposure.exposure": -0.5})
waiter.join(10)
check(asked.get("answer", {}).get("values") == {"exposure.exposure": -0.5} and asked["at"] - sent_at < 5,      # far below the 20 s the question is held
      "the app's slider reaches the tablet at once: %r" % asked)
eng.live(imgid=ids[1], open=True)
time.sleep(0.2)
opened = json.loads(http("GET", "/api/live?since=%d&db=%d" % (asked["answer"]["serial"], asked["answer"]["db_version"]), tok=tok)[1])
check(opened["open"] and opened["imgid"] == ids[1], "the tablet hears which photo the app opened: %r" % opened)
check(not eng.call("get_history", imgid=ids[0]).result(30).json or
      not any(x["operation"] == "exposure" and x["enabled"] and x["fields"].get("exposure") == 1.25
              for x in eng.call("get_history", imgid=ids[0]).result(30).json), "live values are not saved")
lives.clear()
http("POST", "/api/call", {"name": "reset_history", "arguments": {"imgid": ids[0]}}, tok)
time.sleep(0.3)
check(any(m.get("reload") for m in lives), "a reset on the tablet has the app read the photo again: %r" % lives)

# wrong PINs lock the door for a while; then the right one still works after the wait would be 30 s, so test last
for _ in range(5):
    code = http("POST", "/api/login", {"pin": "9999"})[0]
check(code == 401 or code == 429, "five wrong PINs")
check(http("POST", "/api/login", {"pin": "4242"})[0] == 429, "after five wrong PINs even the right one waits")
check(http("GET", "/api/status", tok=tok)[0] == 200, "a signed-in browser is not locked out")
if sys.platform.startswith("linux"):
    other = HTTPConnection("127.0.0.1", st["port"], timeout=30, source_address=("127.0.0.2", 0))
    other.request("POST", "/api/login", json.dumps({"pin": "4242"}))
    check(other.getresponse().status == 200, "wrong PINs from one address do not lock out another")
    other.close()

# a flood of connections that say nothing must not stop the server
import socket
socks = []
for _ in range(20):
    s = socket.create_connection(("127.0.0.1", st["port"]))
    s.sendall(b"GET /api/status HTTP/1.1\r\nHost: x\r\n")      # never finished
    socks.append(s)
big = socket.create_connection(("127.0.0.1", st["port"]))
big.sendall(b"POST /api/call HTTP/1.1\r\nContent-Length: 99999999999\r\n\r\n")
big.settimeout(10)
try:
    reply = big.recv(100)
except Exception:
    reply = b""
check(b"400" in reply, "an absurd Content-Length is refused")
t0 = time.time()
check(http("GET", "/api/status", tok=tok)[0] == 200 and time.time() - t0 < 5, "silent connections do not block the server")
for s in socks:
    s.close()
big.close()
print("server ok" if len(fails) == 0 else "server FAILED")

# -- 3. a browser -----------------------------------------------------------------------------------------------------
exe = shutil.which("chromium-browser") or shutil.which("chromium") or shutil.which("google-chrome")
try:
    import websocket  # noqa: F401
except ImportError:
    exe = None
if not exe:
    print("skipped: no browser (chromium and python websocket-client), so the page was not driven")
else:
    from remote_browser import Browser
    eng.call("remote_stop").result(10)
    st = eng.call("remote_start", port=0, pin="7777").result(10).json
    b = Browser(exe, tmp=os.environ.get("TMPDIR"))
    try:
        b.go("http://127.0.0.1:%d/" % st["port"])
        b.wait("!!document.getElementById('pin')", "sign-in page")
        b.js("document.getElementById('pin').value='0000'")
        b.tap_sel("#pin-go")
        b.wait("document.getElementById('login-msg').textContent.length>0", "wrong PIN message")
        b.js("document.getElementById('pin').value='7777'")
        b.tap_sel("#pin-go")
        b.wait("document.getElementById('viewer').className.indexOf('hidden')<0", "straight to the photo open on the computer")
        opened_name = os.path.basename([im for im in eng.call("list_images").result(30).json if im["imgid"] == ids[1]][0]["path"])
        check(b.js("document.getElementById('v-name').textContent") == opened_name, "the computer's photo is the one shown")
        check(not b.js("!!document.getElementById('pic')"), "no picture of the photo on the page")
        b.tap_sel("#v-back")
        b.wait("document.querySelectorAll('.tile').length==3", "three tiles")
        b.wait("Array.prototype.every.call(document.querySelectorAll('.tile img'),function(i){return i.complete&&i.naturalWidth>0})", "thumbnails")
        b.tap_sel(".tile")
        b.wait("document.getElementById('viewer').className.indexOf('hidden')<0", "viewer")
        b.wait("document.querySelectorAll('.row').length>60", "sliders")
        b.wait("!document.querySelector('#pane-basic .row .reset').hasAttribute('disabled') || document.getElementById('busy').className.indexOf('hidden')>=0", "edits read")
        name = b.js("document.getElementById('v-name').textContent")
        # a drag on Exposure
        rows = b.js("Array.prototype.map.call(document.querySelectorAll('#pane-basic .row'),function(r){return r.querySelector('.name').textContent})")
        i = rows.index("Exposure")
        r = b.js("(function(){var t=document.querySelectorAll('#pane-basic .row')[%d].querySelector('.track');var r=t.getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()" % i)
        lives.clear()
        # a finger going down over a slider is a scroll, not a change
        b.drag(r[0] + r[2] / 2, r[1] + r[3] / 2, r[0] + r[2] / 2 + 3, r[1] + r[3] / 2 + 90)
        time.sleep(0.3)
        check(b.js("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i) in ("0.00", "0.00 EV"),
              "a vertical swipe leaves the slider alone")
        b.drag(r[0] + r[2] / 2, r[1] + r[3] / 2, r[0] + r[2] * 0.75, r[1] + r[3] / 2)
        for _ in range(100):
            if any("exposure.exposure" in m.get("values", {}) for m in lives):
                break
            time.sleep(0.02)
        check(any("exposure.exposure" in m.get("values", {}) for m in lives), "the app hears the drag")
        shown = b.js("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i)
        check(shown.startswith("+2"), "slider shows %s after a drag to 75%%" % shown)
        cur_id = None
        for _ in range(40):
            hist = [im for im in eng.call("list_images").result(30).json]
            time.sleep(0.25)
            for im in hist:
                h = eng.call("get_history", imgid=im["imgid"]).result(30).json
                if any(x["operation"] == "exposure" and x["fields"].get("exposure", 0) > 2 for x in h):
                    cur_id = im["imgid"]
            if cur_id:
                break
        check(cur_id is not None, "the dragged exposure reached the library")
        # a second slider tap on the plus button
        b.js("document.querySelector('.tab:nth-child(1)').click()")
        pr = b.js("(function(){var e=document.querySelectorAll('#pane-basic .row')[%d].querySelectorAll('.step')[1];var r=e.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]})()" % i)
        before = b.js("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i)
        b.tap(pr[0], pr[1])
        after = b.js("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i)
        check(before != after, "the + button steps the slider (%s -> %s)" % (before, after))
        # Undo takes the drag back
        b.tap_sel("#v-undo")
        time.sleep(0.5)
        check(b.js("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i) == before, "Undo takes the + step back")
        b.tap_sel("#v-undo")
        time.sleep(0.5)
        check(b.js("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i).startswith("0") or
              b.js("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i).startswith("+0"), "Undo takes the drag back")
        time.sleep(1.5)
        # a preset, taken back and put back with everything it did
        def edits():
            return [json.dumps(eng.call("get_history", imgid=im["imgid"]).result(30).json) for im in eng.call("list_images").result(30).json]
        plain = edits()
        b.js("(function(){var s=document.getElementById('v-preset');s.value=Array.prototype.filter.call(s.options,function(o){return o.textContent=='Sepia'})[0].value;"
             "s.dispatchEvent(new Event('change'))})()")
        b.wait("!document.getElementById('v-undo').disabled", "a preset can be undone")
        done = edits()
        check(done != plain, "the preset is in the library")
        b.tap_sel("#v-undo")
        b.wait("!document.getElementById('v-redo').disabled", "undone")
        check(edits() == plain, "Undo takes the preset back")
        b.tap_sel("#v-redo")
        b.wait("document.getElementById('v-redo').disabled", "redone")
        check(edits() == done, "Redo puts it on again")
        b.tap_sel("#v-undo")
        b.wait("!document.getElementById('v-redo').disabled", "undone again")
        # a star, and the next photo
        b.tap_sel("#stars .star:nth-child(3)")
        time.sleep(1.0)
        rated = [im for im in eng.call("list_images").result(30).json if im["rating"] == 3]
        check(len(rated) >= 1, "a star tapped on the tablet is in the library")
        b.tap_sel("#v-next")
        b.wait("document.getElementById('v-name').textContent!=" + json.dumps(name), "next photo")
        b.tap_sel("#v-prev")
        b.wait("document.getElementById('v-name').textContent==" + json.dumps(name), "swipe back")
        # an edit made on the computer shows on the tablet
        current = [im for im in eng.call("list_images").result(30).json if name in json.dumps(im)][0]["imgid"]
        eng.call("commit_edit", imgid=current, stack=[{"operation": "exposure", "params": {"exposure": -1.25}}]).result(30)
        b.wait("document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent.indexOf('1.25')>=0" % i,
               "an edit made on the computer shows on the tablet", timeout=15)
        # each slider puts itself back, and Undo brings the value back
        val = "document.querySelectorAll('#pane-basic .row')[%d].querySelector('.val').textContent" % i
        reset = "document.querySelectorAll('#pane-basic .row')[%d].querySelector('.reset')" % i
        edited = b.js(val)
        check(not b.js(reset + ".disabled"), "an edited slider offers its reset")
        b.js(reset + ".click()")
        check(b.js(val).startswith("0") and b.js(reset + ".disabled"), "the slider's reset puts it back (%s)" % b.js(val))
        time.sleep(1.5)
        check(not any(x["operation"] == "exposure" and x["enabled"] for x in eng.call("get_history", imgid=current).result(30).json),
              "the reset reached the library")
        b.tap_sel("#v-undo")
        check(b.js(val) == edited, "Undo brings the value back")
        time.sleep(1.5)
        # a save the connection loses is sent again until it arrives (issue 356)
        b.js("(function(){var s=XMLHttpRequest.prototype.send;window.dropped=0;XMLHttpRequest.prototype.send=function(d){var x=this;"
             "if(!window.dropped&&String(d).indexOf('commit_edit')>=0){window.dropped=1;setTimeout(function(){x.onerror()},10);return}"
             "return s.call(this,d)}})()")

        def saved_exposure():
            h = eng.call("get_history", imgid=current).result(30).json
            return [x["fields"]["exposure"] for x in h if x["operation"] == "exposure" and x["enabled"]][-1:]

        had = saved_exposure()
        b.tap(pr[0], pr[1])
        time.sleep(5)
        check(b.js("window.dropped") == 1 and saved_exposure() and saved_exposure() != had,
              "the lost save arrived (%s, was %s)" % (saved_exposure(), had))
        # Undo reaches a photo the filter has since hidden (issue 355)
        eng.call("set_rating", imgids=ids[:2], rating=4).result(30)
        b.tap_sel("#v-back")
        b.tap_sel("#lib-refresh")
        time.sleep(1.5)
        b.js("(function(){var s=document.getElementById('minstars');s.value='4';s.dispatchEvent(new Event('change'))})()")
        b.wait("document.querySelectorAll('.tile').length==2", "two four-star photos")
        b.tap_sel(".tile")
        b.wait("document.querySelectorAll('.row').length>60", "viewer again")
        time.sleep(1.0)
        first = b.js("document.getElementById('v-name').textContent")
        b.tap_sel("#stars .star:nth-child(1)")
        time.sleep(0.5)
        b.tap_sel("#v-next")
        b.wait("document.getElementById('v-name').textContent!=" + json.dumps(first), "the other one")
        time.sleep(1.0)
        b.tap_sel("#v-undo")
        b.wait("document.getElementById('v-name').textContent==" + json.dumps(first), "back to the hidden photo")
        time.sleep(1.5)
        ratings = {im["imgid"]: im["rating"] for im in eng.call("list_images").result(30).json}
        check(ratings[ids[0]] == 4 and ratings[ids[1]] == 4, "Undo gave the hidden photo its stars back %s" % ratings)
        # Lighthouse restarted: the page signs in again with the PIN it remembers
        old = b.js("window.localStorage.getItem('lh_token')")
        eng.call("remote_stop").result(10)
        eng.call("remote_start", port=st["port"], pin="7777").result(10)
        b.wait("!!window.localStorage.getItem('lh_token') && window.localStorage.getItem('lh_token')!=" + json.dumps(old) + " && document.getElementById('login').className.indexOf('hidden')>=0 && "
               "document.getElementById('viewer').className.indexOf('hidden')<0", "signed in again by itself", timeout=30)
        b.tap_sel("#v-back")
        b.wait("document.getElementById('library').className.indexOf('hidden')<0", "back to the library")
        errs = [m for m in b.logs if m.startswith("EXC") or ("error" in m and "favicon" not in m and "/api/" not in m)]
        check(not errs, "no script errors in the browser: %r" % errs)
        b.shot(os.path.join(base, "remote.png"))
        print("browser ok" if not errs else "browser FAILED")
    except (AssertionError, RuntimeError) as e:
        try:
            where = b.js("location.href + ' | ' + document.body.innerHTML.slice(0, 200)")
        except Exception:
            where = "?"
        check(False, "browser: %s %r %s" % (e, b.logs[-5:], where))
    finally:
        b.close()

eng.call("remote_stop").result(10)
try:
    urllib.request.urlopen(URL, timeout=3)
    check(False, "server stopped")
except Exception:
    pass
eng.close()
shutil.rmtree(base, ignore_errors=True)
print("remote ok" if not fails else "remote FAILED: %d" % len(fails))
sys.exit(1 if fails else 0)

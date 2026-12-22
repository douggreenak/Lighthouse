"""Tiny Chrome DevTools driver: enough to open the page as a touch tablet, tap, drag, read the DOM and take pictures."""
import json, os, shutil, subprocess, tempfile, time, urllib.request, base64
import websocket


class Browser:
    def __init__(self, exe="chromium-browser", width=1024, height=768, tmp=None):
        self.dir = tempfile.mkdtemp(prefix="cdp", dir=tmp)
        self.proc = subprocess.Popen([exe, "--headless=new", "--no-sandbox", "--disable-gpu", "--remote-debugging-port=0",
                                      "--user-data-dir=" + self.dir, "--window-size=%d,%d" % (width, height), "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        port = None
        for _ in range(100):
            f = os.path.join(self.dir, "DevToolsActivePort")
            if os.path.exists(f):
                port = int(open(f).read().split()[0]); break
            time.sleep(0.2)
        if not port:
            raise RuntimeError("browser did not start")
        tabs = json.load(urllib.request.urlopen("http://127.0.0.1:%d/json" % port))
        page = [t for t in tabs if t["type"] == "page"][0]
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60)
        self.n = 0
        self.logs = []
        self.w, self.h = width, height
        self.send("Page.enable"); self.send("Runtime.enable"); self.send("Log.enable")
        self.send("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2, mobile=True)
        self.send("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)

    def send(self, method, **params):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("method") == "Runtime.exceptionThrown":
                self.logs.append("EXC " + json.dumps(m["params"]["exceptionDetails"].get("exception", {}).get("description", ""))[:300])
            elif m.get("method") == "Runtime.consoleAPICalled":
                self.logs.append("console." + m["params"]["type"] + " " + " ".join(str(a.get("value", a.get("description", ""))) for a in m["params"]["args"]))
            elif m.get("method") == "Log.entryAdded":
                e = m["params"]["entry"]
                if e["level"] in ("error", "warning"): self.logs.append("log " + e["level"] + " " + e["text"][:200] + " " + e.get("url", ""))
            if m.get("id") == mid:
                if "error" in m: raise RuntimeError(method + ": " + json.dumps(m["error"]))
                return m.get("result", {})

    def go(self, url):
        self.send("Page.navigate", url=url); time.sleep(1.0)

    def js(self, expr):
        r = self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=False)
        if "exceptionDetails" in r: raise RuntimeError("js: " + json.dumps(r["exceptionDetails"].get("exception", {}).get("description", r["exceptionDetails"]))[:400])
        return r["result"].get("value")

    def wait(self, expr, what="", timeout=30):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.js(expr): return True
            time.sleep(0.25)
        raise AssertionError("timed out waiting for " + (what or expr))

    def rect(self, sel):
        return self.js("(function(){var e=document.querySelector(%s);if(!e)return null;var r=e.getBoundingClientRect();return {x:r.left,y:r.top,w:r.width,h:r.height}})()" % json.dumps(sel))

    def touch(self, kind, x, y):
        pts = [] if kind == "touchEnd" else [{"x": x, "y": y, "id": 1}]
        self.send("Input.dispatchTouchEvent", type=kind, touchPoints=pts)

    def tap(self, x, y):
        self.touch("touchStart", x, y); time.sleep(0.05); self.touch("touchEnd", x, y); time.sleep(0.15)

    def tap_sel(self, sel):
        r = self.rect(sel)
        assert r, "no element " + sel
        self.tap(r["x"] + r["w"] / 2, r["y"] + r["h"] / 2)

    def drag(self, x0, y0, x1, y1, steps=8):
        self.touch("touchStart", x0, y0)
        for i in range(1, steps + 1):
            self.touch("touchMove", x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps); time.sleep(0.03)
        self.touch("touchEnd", x1, y1); time.sleep(0.15)

    def shot(self, path):
        d = self.send("Page.captureScreenshot", format="png")["data"]
        open(path, "wb").write(base64.b64decode(d))

    def close(self):
        try: self.ws.close()
        except Exception: pass
        self.proc.terminate()
        try: self.proc.wait(10)
        except Exception: self.proc.kill()
        shutil.rmtree(self.dir, ignore_errors=True)

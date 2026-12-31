"""Connection to the Lighthouse engine process (JSON-RPC 2.0 over stdio).

The engine answers requests one at a time, in order, but a client may queue
several. `Engine.call` returns a Future, so callers can have many requests
outstanding; a reader thread matches replies to futures by id.
"""
import base64
import collections
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from concurrent.futures import Future


def _clean(v, depth=0):
    """The value with text that cannot be sent made sendable: a lone surrogate (what a file name that is not valid UTF-8 becomes
    in Python) is not text, the engine cannot read it and the request would never be answered; it is sent as U+FFFD."""
    if isinstance(v, str):
        try:
            v.encode("utf-8")
            return v
        except UnicodeEncodeError:
            return "".join("\ufffd" if 0xD800 <= ord(c) <= 0xDFFF else c for c in v)
    if depth > 200:
        return v
    if isinstance(v, dict):
        return {_clean(k, depth + 1): _clean(x, depth + 1) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x, depth + 1) for x in v]
    return v


class EngineError(Exception):
    """The engine reported an error or could not be reached."""


def find_engine():
    """Locate the engine binary: $LIGHTHOUSE_ENGINE, next to this app, then PATH."""
    env = os.environ.get("LIGHTHOUSE_ENGINE")
    if env:
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    for rel in ("../../../build/bin", "../../bin", "../../../bin", "../../../../bin"):
        cand = os.path.normpath(os.path.join(here, rel, "lighthouse-engine"))
        if os.access(cand, os.X_OK):
            return cand
    return shutil.which("lighthouse-engine") or shutil.which("darktable-mcp")


class Result:
    """One tool result: JSON text, or an image."""

    def __init__(self, raw):
        self.raw = raw
        self.is_error = bool(raw.get("isError"))
        self.cancelled = bool(raw.get("cancelled"))
        self.cached = raw.get("cached")
        self._block = (raw.get("content") or [{}])[0]

    @property
    def text(self):
        return self._block.get("text", "")

    @property
    def json(self):
        return json.loads(self.text)

    @property
    def image_bytes(self):
        return base64.b64decode(self._block["data"]) if self._block.get("type") == "image" else None


class Engine:
    _closing = {}          # configdir -> the thread still shutting its engine down
    _closing_lock = threading.Lock()

    @staticmethod
    def wait_closed(configdir, timeout=600):
        """Wait for an engine still closing on this library, and for what follows its close."""
        with Engine._closing_lock:
            pending = Engine._closing.get(os.path.realpath(configdir))
        if pending is not None:
            pending.join(timeout=timeout)

    def __init__(self, configdir, binary=None, extra_core_args=()):
        self.binary = binary or find_engine()
        if not self.binary:
            raise EngineError("lighthouse-engine was not found; set LIGHTHOUSE_ENGINE")
        os.makedirs(configdir, exist_ok=True)
        self.configdir = os.path.realpath(configdir)
        with Engine._closing_lock:
            pending = Engine._closing.get(self.configdir)
        if pending is not None:
            pending.join(timeout=30)       # the library is locked until the last engine has let go of it
        self._next_id = 0
        self._pending = {}
        self._lock = threading.Lock()
        self._closed = False
        self.death_reason = ""     # what is known about why the engine stopped, once it has
        self._shutdown = False      # set when the owner closes the engine on purpose
        self.on_died = None         # called once, from the reader thread, when the engine stops without being asked
        # called from the reader thread with (what, imgids) when the library changes: what is a list of
        # "images", "ratings", "labels", "tags", "rolls", "styles", "history", or "external" for an edit
        # made by another process
        self.on_change = None
        self.on_live = None          # a tablet moving the sliders: {imgid, values | open | reload}
        self.progress = {}            # what -> fn(id, fraction): listeners for a long job's progress notifications
        # OpenCL compiles every GPU program on the first start of a library: 94 s measured on a
        # Windows PC. The previews are not GPU bound, so it stays off unless asked for.
        gpu = [] if os.environ.get("LIGHTHOUSE_OPENCL") == "1" else ["--disable-opencl"]
        # OpenMP threads that finish early spin, waiting for the next job: measured on 300 thumbnails, 139 ms of CPU each
        # against 50 ms when they sleep, with the same time on the clock. The wait is cheap to leave to the OS.
        env = dict(os.environ)
        env.setdefault("OMP_WAIT_POLICY", "passive")
        self._proc = subprocess.Popen(
            [self.binary, "--core", "--configdir", configdir,
             "--cachedir", os.path.join(configdir, "cache"), *gpu,
             # thumbnails pushed out of memory are kept in the cache folder, on this computer's disk: seen again, they
             # are read from there and not made again from the original (which is slow when that is on a network share)
             "--conf", "cache_disk_backend=TRUE", *extra_core_args],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        # the engine explains why it cannot start (a locked library, say) on stderr
        self._errlines = collections.deque(maxlen=150)
        self._err_thread = threading.Thread(target=self._err_loop, daemon=True)
        self._err_thread.start()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        try:
            self.request("initialize", {"capabilities": {"lighthouse": {"changes": True, "progress": True}}}).result(timeout=60)
        except EngineError as e:
            raise EngineError(self._explain(str(e))) from None

    def _err_loop(self):
        for raw in self._proc.stderr:
            self._errlines.append(raw.decode(errors="replace").rstrip())

    def _explain(self, fallback):
        """The engine's own last words, in plain terms, or `fallback`."""
        self._reader.join(timeout=2)
        text = "\n".join(l for l in self._errlines if l.strip())
        if "lock" in text.lower():
            return ("The library is already open in another Lighthouse window or "
                    "program. Close it and try again.")
        return text[-400:] if text else fallback

    def request(self, method, params):
        fut = Future()
        with self._lock:
            if self._closed:
                fut.set_exception(EngineError("the engine is not running"))
                return fut
            self._next_id += 1
            rid = self._next_id
            self._pending[rid] = fut
            line = json.dumps({"jsonrpc": "2.0", "id": rid, "method": method,
                               "params": _clean(params)}) + "\n"
            try:
                self._proc.stdin.write(line.encode())
                self._proc.stdin.flush()
            except (OSError, ValueError):      # ValueError: closed by close() just now
                self._pending.pop(rid, None)
                fut.set_exception(EngineError("the engine stopped"))
        return fut

    def live(self, **params):
        """Say what the open photo's sliders are at, for a tablet that is watching. Nothing comes back."""
        line = json.dumps({"jsonrpc": "2.0", "method": "lighthouse/live", "params": params}) + "\n"
        with self._lock:
            if self._closed:
                return
            try:
                self._proc.stdin.write(line.encode())
                self._proc.stdin.flush()
            except (OSError, ValueError):      # ValueError: closed by close() just now
                pass

    def call(self, tool, **arguments):
        """Run a tool; the Future yields a Result, or raises EngineError."""
        outer = Future()
        inner = self.request("tools/call", {"name": tool, "arguments": arguments})

        def done(f):
            try:
                outer.set_result(Result(f.result()))
            except Exception as e:  # noqa: BLE001 - forwarded to the caller
                outer.set_exception(e)
        inner.add_done_callback(done)
        return outer

    def _read_loop(self):
        try:
            for raw in self._proc.stdout:
                try:
                    self._handle(raw)
                except Exception:   # noqa: BLE001 - one bad line must not end the reader: every waiting request would hang
                    continue
        except (OSError, ValueError):
            pass
        finally:
            # stdout closed: fail whatever is still waiting
            with self._lock:
                self._closed = True
                waiting, self._pending = self._pending, {}
            for fut in waiting.values():
                if not fut.done():
                    fut.set_exception(EngineError("the engine stopped"))
            if not self._shutdown:
                self._record_death()
                if self.on_died:
                    try:
                        self.on_died()
                    except Exception:       # noqa: BLE001 - a bad listener must not hide the end of the reader
                        pass

    def _handle(self, raw):
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        if msg.get("method") == "notifications/lighthouse/changed" and self.on_change:
            params = msg.get("params") or {}
            try:
                self.on_change(list(params.get("what", [])), list(params.get("imgids", [])))
            except Exception:   # a bad listener must not stop the replies
                pass
            return
        if msg.get("method") == "notifications/lighthouse/live":
            if self.on_live:
                try:
                    self.on_live(msg.get("params") or {})
                except Exception:   # noqa: BLE001 - a bad listener must not stop the replies
                    pass
            return
        if msg.get("method") == "notifications/lighthouse/progress":
            params = msg.get("params") or {}
            fn = self.progress.get(params.get("what", ""))
            if fn:
                try:
                    fn(params.get("id", ""), float(params.get("progress", 0)))
                except Exception:   # noqa: BLE001 - a bad listener must not stop the replies
                    pass
            return
        with self._lock:
            fut = self._pending.pop(msg.get("id"), None)
        if fut is None:
            return
        if "error" in msg:
            err = msg["error"]
            fut.set_exception(EngineError(err.get("message", "error") if isinstance(err, dict) else str(err)))
        else:
            fut.set_result(msg.get("result"))

    @property
    def alive(self):
        return not self._closed and self._proc.poll() is None

    def _record_death(self):
        """Keep how the engine ended: the exit status and its last words, in `death_reason` and in a log beside the library."""
        try:
            code = self._proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            code = None
        self._err_thread.join(timeout=3)     # the last lines on stderr (a crash's trace) are still arriving
        tail = "\n".join(l for l in self._errlines if l.strip())[-6000:]
        if code is None:
            how = "The engine stopped answering."
        elif code < 0:
            try:
                how = "The engine was ended by signal %s (%s)." % (-code, signal.Signals(-code).name)
            except ValueError:
                how = "The engine was ended by signal %d." % -code
        else:
            how = "The engine exited with status %d." % code
        self.death_reason = how + (("\n\n" + tail) if tail else "")
        try:
            with open(os.path.join(self.configdir, "engine-crash.log"), "a", encoding="utf-8") as f:
                f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), self.death_reason.replace("\n", "\n    ")))
        except OSError:
            pass

    def close(self):
        self._shutdown = True
        try:
            self._proc.stdin.close()
            self._proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            self._proc.kill()

    def close_async(self, after=None):
        """Let the engine go without making the caller wait: it saves and exits in a thread of its own (it takes
        seconds on a big library), and opening the same library again waits for it."""
        def work():
            self.close()
            if after is not None:           # what has to wait until the library is let go of (a copy to a network share)
                try:
                    after()
                except Exception:   # noqa: BLE001 - nothing here may stop the process from ending
                    pass
        t = threading.Thread(target=work)
        with Engine._closing_lock:
            Engine._closing[os.path.realpath(self.configdir)] = t
        t.start()

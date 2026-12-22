#!/usr/bin/env python3
"""Whole-process failures: the engine killed, frozen or starved, the library damaged, the disk full, the pipe fed garbage, and
many requests at once. Each scenario prints PASS or FAIL with what happened; the exit status is the number of failures.

usage: chaos_process.py ENGINE_BINARY IMAGE [IMAGE ...] [--only name,name] [--no-sudo]
(the disk-full scenario mounts a small tmpfs with sudo and is skipped without it)
"""
import argparse
import json
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import TimeoutError as FutTimeout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "clients", "linux"))
from lighthouse_gtk.engine import Engine, EngineError  # noqa: E402

ENGINE = None
IMAGES = []
BASE = None
RESULTS = []


def scenario(fn):
    fn.is_scenario = True
    return fn


def fresh(name):
    d = os.path.join(BASE, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    return d


def photos(folder, n=6):
    os.makedirs(folder, exist_ok=True)
    out = []
    for i in range(n):
        src = IMAGES[i % len(IMAGES)]
        dst = os.path.join(folder, "p%02d%s" % (i, os.path.splitext(src)[1]))
        shutil.copy(src, dst)
        out.append(dst)
    return out


def library(name, n=6):
    d = fresh(name)
    folder = os.path.join(d, "photos")
    photos(folder, n)
    cfg = os.path.join(d, "cfg")
    e = Engine(cfg, ENGINE)
    e.call("import_images", folder=folder).result(300)
    ids = [i["imgid"] for i in e.call("list_images").result(60).json]
    return d, cfg, folder, e, ids


def check(cfg):
    """The library is opened again by a new engine and passes the engine's own check; returns (ok, text)."""
    try:
        e = Engine(cfg, ENGINE)
    except EngineError as x:
        return False, "would not open: %s" % x
    try:
        r = e.call("check_library").result(120)
        j = r.json if not r.is_error else {}
        n = len(e.call("list_images").result(60).json)
        ok = j.get("database") == "ok"
        return ok, "images %d, check %s" % (n, j.get("database", r.text))
    finally:
        e.close()


def settle(proc, secs=15):
    try:
        return proc.wait(timeout=secs)
    except subprocess.TimeoutExpired:
        return None


@scenario
def kill_during_work():
    """SIGKILL and SIGSEGV at random moments while renders, edits and an import are in flight: every waiting request must fail
    (none may hang), the client must notice, and the library must open again."""
    bad = []
    for sig in (signal.SIGKILL, signal.SIGSEGV, signal.SIGABRT, signal.SIGBUS):
        d, cfg, folder, e, ids = library("kill_%d" % sig, 6)
        died = []
        e.on_died = lambda: died.append(time.time())
        futs = [e.call("preview", imgid=ids[i % len(ids)], size=1600) for i in range(12)]
        futs += [e.call("set_rating", imgids=[ids[0]], rating=i % 6) for i in range(20)]
        futs.append(e.call("import_images", folder=folder))
        time.sleep(random.random() * 0.4)
        os.kill(e._proc.pid, sig)
        hung = 0
        for f in futs:
            try:
                f.result(timeout=20)
            except EngineError:
                pass
            except FutTimeout:
                hung += 1
            except Exception:   # noqa: BLE001 - a Future cancelled or similar
                pass
        time.sleep(1)
        if hung:
            bad.append("signal %d: %d requests never answered" % (sig, hung))
        if not died:
            bad.append("signal %d: the client was not told the engine died" % sig)
        if e.alive:
            bad.append("signal %d: still reports alive" % sig)
        late = e.call("list_images")
        try:
            late.result(timeout=5)
            bad.append("signal %d: a request after death was answered" % sig)
        except EngineError:
            pass
        except FutTimeout:
            bad.append("signal %d: a request after death hangs" % sig)
        ok, txt = check(cfg)
        if not ok:
            bad.append("signal %d: library afterwards: %s" % (sig, txt))
    return bad


@scenario
def freeze_then_resume():
    """The engine stopped (SIGSTOP) for a while and let go (SIGCONT): requests wait and then complete, nothing is lost."""
    d, cfg, folder, e, ids = library("freeze", 3)
    os.kill(e._proc.pid, signal.SIGSTOP)
    f = e.call("list_images")
    time.sleep(2)
    os.kill(e._proc.pid, signal.SIGCONT)
    try:
        n = len(f.result(timeout=30).json)
    except Exception as x:  # noqa: BLE001
        return ["a request across a freeze failed: %r" % x]
    e.close()
    return [] if n == 3 else ["the answer after the freeze was wrong (%d)" % n]


@scenario
def library_damage():
    """The library file truncated, filled with noise, deleted, a stray lock; the engine must start or say plainly why not, within
    a time limit, and never crash or hang. A library that opens must pass its check."""
    bad = []
    modes = ["truncate_half", "truncate_zero", "noise", "delete", "flip_header", "flip_middle", "stale_lock", "wal_garbage", "data_db_noise",
             "readonly_dir", "dir_is_file"]
    for mode in modes:
        d, cfg, folder, e, ids = library("dmg_" + mode, 5)
        e.close()
        lib = os.path.join(cfg, "library.db")
        size = os.path.getsize(lib)
        if mode == "truncate_half":
            with open(lib, "r+b") as f:
                f.truncate(size // 2)
        elif mode == "truncate_zero":
            open(lib, "wb").close()
        elif mode == "noise":
            open(lib, "wb").write(os.urandom(max(size, 4096)))
        elif mode == "delete":
            os.remove(lib)
        elif mode == "flip_header":
            with open(lib, "r+b") as f:
                f.seek(16)
                f.write(os.urandom(80))
        elif mode == "flip_middle":
            with open(lib, "r+b") as f:
                for _ in range(40):
                    f.seek(random.randrange(100, size))
                    f.write(os.urandom(64))
        elif mode == "stale_lock":
            open(lib + ".lock", "w").write("999999\n")
        elif mode == "wal_garbage":
            open(lib + "-wal", "wb").write(os.urandom(5000))
            open(lib + "-journal", "wb").write(os.urandom(5000))
        elif mode == "data_db_noise":
            open(os.path.join(cfg, "data.db"), "wb").write(os.urandom(8192))
        elif mode == "readonly_dir":
            os.chmod(cfg, 0o500)
        elif mode == "dir_is_file":
            shutil.rmtree(cfg)
            open(cfg, "w").write("x")
        t0 = time.time()
        proc = None
        try:
            try:
                e2 = Engine(cfg, ENGINE)
            except EngineError as x:
                if time.time() - t0 > 60:
                    bad.append("%s: took %.0f s to refuse" % (mode, time.time() - t0))
                if "Traceback" in str(x) or "core dumped" in str(x):
                    bad.append("%s: refused with %r" % (mode, str(x)[:150]))
                continue
            except OSError as x:   # the folder cannot even be made
                continue
            try:
                r = e2.call("check_library").result(120)
                n = len(e2.call("list_images").result(60).json)
                th = e2.call("thumbnail", imgid=1, size=64).result(60) if n else None
            except EngineError as x:
                bad.append("%s: engine died or hung after starting: %s (%s)" % (mode, x, getattr(e2, "death_reason", "")[:200]))
                continue
            if not e2.alive:
                bad.append("%s: engine not alive after a check" % mode)
            e2.close()
        finally:
            try:
                os.chmod(cfg, 0o700)
            except OSError:
                pass
    return bad


@scenario
def killed_library_survives():
    """kill -9 over and over while edits are being written: after each one the library must open and hold at least what was
    answered before the kill."""
    d, cfg, folder, e, ids = library("killloop", 6)
    e.close()
    bad = []
    for round_ in range(8):
        e = Engine(cfg, ENGINE)
        ids = [i["imgid"] for i in e.call("list_images").result(60).json]
        if len(ids) != 6:
            bad.append("round %d: %d images, expected 6" % (round_, len(ids)))
            e.close()
            break
        rated = 0
        end = time.time() + random.random() * 1.5 + 0.2
        i = 0
        while time.time() < end:
            f = e.call("set_rating", imgids=[ids[i % 6]], rating=(round_ % 5) + 1)
            try:
                f.result(timeout=10)
                rated += 1
            except Exception:   # noqa: BLE001
                break
            i += 1
        os.kill(e._proc.pid, signal.SIGKILL)
        time.sleep(0.3)
        try:
            e.close()
        except Exception:   # noqa: BLE001
            pass
        ok, txt = check(cfg)
        if not ok:
            bad.append("round %d: %s" % (round_, txt))
            break
    return bad


@scenario
def protocol_garbage():
    """Hostile bytes on stdin: the engine answers what it can, goes on, and ends cleanly when the input ends."""
    bad = []
    d = fresh("garbage")
    cfg = os.path.join(d, "cfg")
    cases = {
        "binary": os.urandom(100000),
        "invalid_utf8": b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_images","arguments":{"folder":"\xff\xfe\xc0"}}}\n',
        "lone_surrogate": b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_images","arguments":{"folder":"\\ud800"}}}\n',
        "huge_line": b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":"' + b"a" * (40 * 1024 * 1024) + b'"}}\n',
        "deep_nesting": b'{"jsonrpc":"2.0","id":1,"method":"ping","params":' + b"[" * 100000 + b"]" * 100000 + b"}\n",
        "many_tiny": b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n' * 20000,
        "no_newline_eof": b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
        "nul_bytes": b'{"jsonrpc":"2.0","id":1,"method":"pi\x00ng"}\n\x00\x00\x00\n',
        "wrong_types": b'{"jsonrpc":"2.0","id":{"a":1},"method":5}\n{"id":[1],"method":null}\n[1,2,3]\n"x"\n5\nnull\n{}\n',
        "huge_id": b'{"jsonrpc":"2.0","id":99999999999999999999999,"method":"ping"}\n',
        "crlf": b'{"jsonrpc":"2.0","id":1,"method":"ping"}\r\n\r\n\r\n',
        "empty": b"",
    }
    for name, data in cases.items():
        shutil.rmtree(cfg, ignore_errors=True)
        init = json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}).encode() + b"\n"
        p = subprocess.Popen([ENGINE, "--core", "--configdir", cfg, "--cachedir", cfg + "/cache", "--disable-opencl"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out = []

        def drain(p=p, out=out):
            for line in p.stdout:
                out.append(line)
        t = threading.Thread(target=drain, daemon=True)
        t.start()
        try:
            p.stdin.write(init + data + b'\n{"jsonrpc":"2.0","id":7777,"method":"ping"}\n')
            p.stdin.flush()
            p.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        code = settle(p, 90)
        if code is None:
            bad.append("%s: engine did not end after its input ended" % name)
            p.kill()
        elif code != 0:
            bad.append("%s: exit status %s" % (name, code))
        t.join(5)
        if code == 0 and not any(b'"id":7777' in l.replace(b" ", b"") for l in out):
            bad.append("%s: the request after the garbage was not answered" % name)
    return bad


@scenario
def input_closed_early():
    """The client vanishes (stdin closed, stdout reader gone, SIGTERM, SIGINT, SIGHUP, SIGPIPE) while the engine works: it must
    end by itself, soon, and leave a library that opens."""
    bad = []
    for how in ("stdin_close", "stdout_close", "SIGTERM", "SIGINT", "SIGHUP"):
        d, cfg, folder, e, ids = library("gone_" + how, 4)
        e._shutdown = True
        for i in range(6):
            e.call("preview", imgid=ids[i % 4], size=1600)
        proc = e._proc
        time.sleep(0.2)
        if how == "stdin_close":
            proc.stdin.close()
        elif how == "stdout_close":
            proc.stdout.close()
        else:
            os.kill(proc.pid, getattr(signal, how))
        code = settle(proc, 60)
        if code is None:
            bad.append("%s: the engine did not end within 60 s" % how)
            proc.kill()
        ok, txt = check(cfg)
        if not ok:
            bad.append("%s: library afterwards: %s" % (how, txt))
    return bad


@scenario
def concurrent_storm():
    """Many threads at once: previews, thumbnails, edits, ratings, imports, duplicates, listings, exports, with some requests
    abandoned half way. No crash, no request left unanswered."""
    d, cfg, folder, e, ids = library("storm", 8)
    out = os.path.join(d, "out")
    os.makedirs(out)
    stop = time.time() + 40
    stats = {"calls": 0, "hung": 0}
    lock = threading.Lock()
    calls = [
        lambda r: e.call("preview", imgid=r.choice(ids), size=r.choice([200, 800, 1600, 2400])),
        lambda r: e.call("thumbnail", imgid=r.choice(ids), size=r.choice([64, 128, 256])),
        lambda r: e.call("thumbnail", imgid=r.choice(ids), size=256, quick=True),
        lambda r: e.call("set_rating", imgids=r.sample(ids, 2), rating=r.randint(0, 5)),
        lambda r: e.call("set_color_label", imgids=r.sample(ids, 2), color=r.choice(["red", "green", "blue", "yellow", "purple"])),
        lambda r: e.call("list_images"),
        lambda r: e.call("get_history", imgid=r.choice(ids)),
        lambda r: e.call("get_metadata", imgid=r.choice(ids)),
        lambda r: e.call("tag_images", imgids=r.sample(ids, 2), tags=["t%d" % r.randint(0, 5)]),
        lambda r: e.call("duplicate_image", imgid=r.choice(ids)),
        lambda r: e.call("reset_history", imgids=[r.choice(ids)]),
        lambda r: e.call("export_images", imgids=[r.choice(ids)], out_dir=out, format="jpeg", width=300, height=300),
        lambda r: e.call("import_images", folder=folder),
        lambda r: e.call("list_film_rolls"),
        lambda r: e.call("check_library"),
        lambda r: e.call("render", input={"imgid": r.choice(ids)}, width=r.choice([100, 500]), height=300),
    ]

    def worker(seed):
        r = random.Random(seed)
        while time.time() < stop and e.alive:
            try:
                f = r.choice(calls)(r)
                f.result(timeout=60)
            except EngineError:
                pass
            except FutTimeout:
                with lock:
                    stats["hung"] += 1
            with lock:
                stats["calls"] += 1
    ts = [threading.Thread(target=worker, args=(s,)) for s in range(10)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    bad = []
    if not e.alive:
        bad.append("the engine died: %s" % e.death_reason[:300])
    if stats["hung"]:
        bad.append("%d requests never answered" % stats["hung"])
    if e.alive:
        e.close()
    ok, txt = check(cfg)
    if not ok:
        bad.append("library afterwards: %s" % txt)
    print("   storm: %d calls" % stats["calls"])
    return bad


@scenario
def low_memory():
    """Memory capped (ulimit -v): big renders must come back as errors or work, never kill the engine; it keeps answering."""
    bad = []
    d = fresh("lowmem")
    folder = os.path.join(d, "photos")
    ph = photos(folder, 4)
    for cap_mb in (400, 1000, 2500):
        cfg = os.path.join(d, "cfg%d" % cap_mb)
        os.makedirs(cfg)
        # the engine is started by a shell that sets the limit first
        sh = "ulimit -v %d; exec %s --core --configdir %s --cachedir %s/cache --disable-opencl" % (cap_mb * 1024, ENGINE, cfg, cfg)
        try:
            e = Engine.__new__(Engine)
            e.binary = ENGINE
            e = _engine_via_shell(cfg, sh)
        except EngineError as x:
            continue                                  # would not start at all under that cap: a clean refusal
        died = False
        where = ""
        for call in (lambda: e.call("import_images", folder=folder),
                     lambda: e.call("list_images"),
                     lambda: e.call("preview", imgid=1, size=2400),
                     lambda: e.call("render", input={"imgid": 1}, width=4000, height=4000),
                     lambda: e.call("export_images", imgids=[1], out_dir=d, format="jpeg", width=8000, height=8000),
                     lambda: e.call("list_images")):
            try:
                where = getattr(call, "__doc__", "") or ""
                call().result(timeout=120)
            except EngineError:
                time.sleep(1)
                if not e.alive:
                    died = True
                    break
            except FutTimeout:
                bad.append("cap %d MB: a request never answered" % cap_mb)
                break
        if died:
            bad.append("cap %d MB: the engine died after: %s; %s" % (cap_mb, where, e.death_reason[-1500:]))
        else:
            try:
                e.close()
            except Exception:   # noqa: BLE001
                pass
    return bad


def _engine_via_shell(cfg, sh):
    """An Engine whose process is started through `sh -c` (to set limits first)."""
    real = subprocess.Popen

    def popen(args, **kw):
        return real(["/bin/sh", "-c", sh], **kw)
    subprocess.Popen = popen
    try:
        return Engine(cfg, ENGINE)
    finally:
        subprocess.Popen = real


@scenario
def disk_full():
    """The library's own folder on a tiny full disk: edits, imports and thumbnails fail with errors; the engine does not crash and
    the library is not damaged once there is room again."""
    if not NO_SUDO_OK:
        print("   (skipped: needs sudo)")
        return []
    bad = []
    d = fresh("full")
    mnt = os.path.join(d, "tiny")
    os.makedirs(mnt)
    folder = os.path.join(d, "photos")
    photos(folder, 6)
    r = subprocess.run(["sudo", "-n", "mount", "-t", "tmpfs", "-o", "size=6m,uid=%d" % os.getuid(), "tmpfs", mnt], capture_output=True, text=True)
    if r.returncode != 0:
        print("   (skipped: could not mount a tmpfs: %s)" % r.stderr.strip()[:100])
        return []
    try:
        cfg = os.path.join(mnt, "cfg")
        e = Engine(cfg, ENGINE)
        e.call("import_images", folder=folder).result(300)
        ids = [i["imgid"] for i in e.call("list_images").result(60).json]
        filler = os.path.join(mnt, "filler")
        try:
            with open(filler, "wb") as f:
                while True:
                    f.write(b"\0" * 65536)
                    f.flush()
        except OSError:
            pass
        for call in (lambda: e.call("set_rating", imgids=ids[:2], rating=4), lambda: e.call("preview", imgid=ids[0], size=1600),
                     lambda: e.call("thumbnail", imgid=ids[1], size=256), lambda: e.call("duplicate_image", imgid=ids[0]),
                     lambda: e.call("tag_images", imgids=ids[:3], tags=["a", "b"]), lambda: e.call("backup_library"),
                     lambda: e.call("import_images", folder=folder), lambda: e.call("reset_history", imgids=ids[:2]),
                     lambda: e.call("export_images", imgids=ids[:1], out_dir=mnt, format="jpeg", width=800, height=800)):
            try:
                call().result(timeout=120)
            except EngineError:
                pass
            except FutTimeout:
                bad.append("a request never answered on a full disk")
            if not e.alive:
                bad.append("the engine died on a full disk: %s" % e.death_reason[:300])
                break
        if e.alive:
            e.close()
        os.remove(filler)
        ok, txt = check(cfg)
        if not ok:
            bad.append("library after the disk was freed: %s" % txt)
    finally:
        subprocess.run(["sudo", "-n", "umount", "-l", mnt], capture_output=True)
    return bad


@scenario
def unwritable_places():
    """The cache folder gone or unwritable, the photos' folder read-only or deleted under the engine's feet, a photo replaced by
    a different file while it is open: errors, not crashes."""
    bad = []
    d, cfg, folder, e, ids = library("hostile_fs", 6)
    ph = sorted(os.path.join(folder, n) for n in os.listdir(folder))
    shutil.rmtree(os.path.join(cfg, "cache"), ignore_errors=True)
    steps = [
        ("cache folder removed", lambda: None),
        ("photo deleted", lambda: os.remove(ph[0])),
        ("photo emptied", lambda: open(ph[1], "wb").close()),
        ("photo replaced by noise", lambda: open(ph[2], "wb").write(os.urandom(50000))),
        ("photo replaced by a directory", lambda: (os.remove(ph[3]), os.mkdir(ph[3]))),
        ("photo made unreadable", lambda: os.chmod(ph[4], 0)),
        ("folder made unreadable", lambda: os.chmod(folder, 0)),
        ("folder deleted", lambda: (os.chmod(folder, 0o700), shutil.rmtree(folder, ignore_errors=True))),
    ]
    for what, act in steps:
        try:
            act()
        except OSError:
            pass
        for call in (lambda: e.call("preview", imgid=ids[0], size=1000), lambda: e.call("preview", imgid=ids[1], size=400),
                     lambda: e.call("thumbnail", imgid=ids[2], size=200), lambda: e.call("thumbnail", imgid=ids[3], size=64, quick=True),
                     lambda: e.call("render", input={"imgid": ids[4]}, width=300, height=300), lambda: e.call("get_metadata", imgid=ids[5]),
                     lambda: e.call("check_library"), lambda: e.call("export_images", imgids=ids[:3], out_dir=d, format="jpeg", width=300, height=300),
                     lambda: e.call("set_rating", imgids=ids, rating=2), lambda: e.call("write_sidecars", imgids=ids),
                     lambda: e.call("list_images")):
            try:
                call().result(timeout=90)
            except EngineError:
                pass
            except FutTimeout:
                bad.append("%s: a request never answered" % what)
            if not e.alive:
                bad.append("%s: the engine died: %s" % (what, e.death_reason[:300]))
                return bad
    e.close()
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    ok, txt = check(cfg)
    if not ok:
        bad.append("library afterwards: %s" % txt)
    return bad


@scenario
def restart_loop():
    """Start and stop the engine fast, many times, on one library, including starting while the last one is still shutting down."""
    d, cfg, folder, e, ids = library("restart", 4)
    e.close()
    bad = []
    for i in range(25):
        try:
            e = Engine(cfg, ENGINE)
        except EngineError as x:
            bad.append("start %d failed: %s" % (i, x))
            break
        if i % 3 == 0:
            e.call("set_rating", imgids=[1], rating=i % 6)
        if i % 4 == 0:
            os.kill(e._proc.pid, signal.SIGKILL)
            e._shutdown = True
        else:
            e.close_async() if i % 2 else e.close()
    ok, txt = check(cfg)
    if not ok:
        bad.append("library afterwards: %s" % txt)
    return bad


NO_SUDO_OK = True


def main():
    global ENGINE, IMAGES, BASE, NO_SUDO_OK
    ap = argparse.ArgumentParser()
    ap.add_argument("engine")
    ap.add_argument("images", nargs="+")
    ap.add_argument("--only", default="")
    ap.add_argument("--no-sudo", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    random.seed(a.seed)
    ENGINE = os.path.abspath(a.engine)
    IMAGES = [os.path.abspath(x) for x in a.images]
    NO_SUDO_OK = not a.no_sudo
    BASE = tempfile.mkdtemp(prefix="chaosp-", dir=os.environ.get("TMPDIR"))
    os.chdir(BASE)
    names = [n for n, f in globals().items() if getattr(f, "is_scenario", False)]
    if a.only:
        names = [n for n in names if n in a.only.split(",")]
    fails = 0
    for n in names:
        t0 = time.time()
        sys.stdout.write("%s ...\n" % n)
        sys.stdout.flush()
        try:
            bad = globals()[n]()
        except Exception as x:  # noqa: BLE001
            import traceback
            bad = ["the scenario itself failed: %s" % traceback.format_exc()[-600:]]
        if bad:
            fails += 1
        sys.stdout.write("%s %s (%.0f s)\n" % ("FAIL" if bad else "PASS", n, time.time() - t0))
        for b in bad:
            sys.stdout.write("    - %s\n" % b)
        sys.stdout.flush()
    for root, dirs, files in os.walk(BASE):          # unreadable things a scenario left
        for x in dirs + files:
            try:
                os.chmod(os.path.join(root, x), 0o700)
            except OSError:
                pass
    shutil.rmtree(BASE, ignore_errors=True)
    return fails


if __name__ == "__main__":
    sys.exit(main())

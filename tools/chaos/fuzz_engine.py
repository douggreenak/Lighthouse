#!/usr/bin/env python3
"""Throw bad arguments at every engine tool and see whether the engine survives.

For each tool, a call that is as valid as the schema allows is made, then repeated with one argument at a time swapped for a
bad value (wrong type, missing, huge, negative, out of range, hostile text), and then with random combinations. After each call
the engine must still be running and must answer a simple request. A call that kills the engine, or never answers, is a bug:
it is written to the report with the exact request, and the engine is started again on the same library to carry on.

usage: fuzz_engine.py ENGINE_BINARY IMAGE [IMAGE ...] [--seed N] [--rounds N] [--only tool,tool] [--report FILE]
Everything happens in a scratch folder (the current directory is a scratch folder too, so relative paths stay inside it).
"""
import argparse
import collections
import json
import os
import random
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "clients", "linux"))
from lighthouse_gtk.engine import Engine, EngineError  # noqa: E402

# never called: it fetches models from the network
SKIP = {"download_ai_model"}
# the tool names the engine answers to that data/mcp_tools.json does not describe
UNLISTED = ["view", "commit_edit", "auto_settings"]
CALL_TIMEOUT = 40


def bad_values(kind, ctx):
    """Values of the wrong sort, or of the right sort that nothing sensible sends."""
    common = [None, True, False, "", "x", [], {}, [None], {"a": 1}, -1, 0, 2 ** 31, -2 ** 31, 2 ** 53, 1.5, 1e308, -1e308, 1e-320]
    if kind == "integer":
        return common + [1, 2, 3, 2 ** 31 - 1, 2 ** 63 - 1, 2 ** 64, -2 ** 63, 999999, "1", "NaN", 0.0, -0.0]
    if kind == "number":
        return common + [0.5, 1.0, -1.0, 100.0, "1.5", 1e300, 5e-324]
    if kind == "boolean":
        return common + [1, 0, "true", "false"]
    if kind == "array":
        return common + [[0], [1, 2, 3], list(range(2000)), [ctx["ids"][0]] * 500, ["a"] * 50, [[1, [2, [3]]]], [-1], [2 ** 31]]
    if kind == "object":
        deep = cur = {}
        for _ in range(400):
            cur["a"] = {}
            cur = cur["a"]
        return common + [{"a": 1, "b": [1, 2]}, {"": ""}, deep, {"x" * 5000: 1}, {"exposure": "x"}, {"mode": 7}]
    # strings: text that has broken parsers before
    return common + ["a" * 100000, "a" * 5000, "\u0000", "a\u0000b", "..", "../..", ".", "%s%s%s%n", "%", "{}", "\\", "\\\\?\\C:\\x",
                     "\u00e9\u4e2d\u6587\U0001f600", "\ud800", "\n\r\t", "-rf", "--help", "~", "$HOME", "`id`", "'; DROP TABLE images;--",
                     ctx["folder"], ctx["folder"] + "/nope", ctx["photos"][0], ctx["photos"][0] + ".missing", ctx["scratch"],
                     os.path.join(ctx["scratch"], "x" * 300), "/dev/null", "sdfsdf", "NaN", "null", "true", "0", "-1"]


def good_value(name, prop, ctx, rnd):
    """A value that makes the call as valid as can be told from the schema and the name."""
    t = prop.get("type", "string")
    if "enum" in prop:
        return rnd.choice(prop["enum"])
    n = name.lower()
    if t == "integer":
        if n in ("imgid", "id", "image_id", "source", "result"):
            return rnd.choice(ctx["ids"])
        if "film" in n:
            return ctx["film"]
        if n in ("rating",):
            return rnd.randint(0, 5)
        if n in ("limit", "size", "width", "height", "max_size"):
            return rnd.choice([1, 64, 256, 800])
        return rnd.choice([0, 1, 3])
    if t == "number":
        return rnd.choice([0.0, 0.5, 1.0, 50.0])
    if t == "boolean":
        return rnd.choice([True, False])
    if t == "array":
        if "id" in n:
            return rnd.sample(ctx["ids"], k=min(len(ctx["ids"]), rnd.randint(1, 3)))
        if n in ("paths", "files", "sources"):
            return rnd.sample(ctx["photos"], k=min(len(ctx["photos"]), 2))
        return []
    if t == "object":
        return {}
    # strings
    if n in ("folder", "dir", "directory", "path_dir", "source_dir", "dest_dir", "destination"):
        return rnd.choice([ctx["folder"], ctx["scratch"]])
    if n in ("path", "input", "file", "output", "out_path", "output_path", "target"):
        return rnd.choice(ctx["photos"] + [os.path.join(ctx["scratch"], "out_%d.jpg" % rnd.randint(0, 3))])
    if n in ("operation", "module", "op"):
        return rnd.choice(["exposure", "colorbalancergb", "sharpen", "filmicrgb", "temperature", "nope"])
    if n in ("mode",):
        return rnd.choice(["hdr", "panorama"])
    if n == "color":
        return rnd.choice(["red", "green", "blue"])
    if n in ("name", "tag", "label", "style"):
        return rnd.choice(["a", "Trip", "x|y"])
    return rnd.choice(["a", "1", ctx["folder"]])


def make_args(schema, ctx, rnd, fill_optional=0.5):
    props = (schema or {}).get("properties", {}) or {}
    req = set((schema or {}).get("required", []) or [])
    args = {}
    for k, p in props.items():
        if k in req or rnd.random() < fill_optional:
            args[k] = good_value(k, p if isinstance(p, dict) else {}, ctx, rnd)
    return args


class Runner:
    def __init__(self, binary, cfg, report):
        self.binary, self.cfg, self.report = binary, cfg, report
        self.eng = None
        self.crashes = []
        self.hangs = []
        self.errors_ok = 0
        self.calls = 0
        self.recent = collections.deque(maxlen=6)     # the last requests, for the report when one goes wrong
        self.start()

    def start(self):
        self.eng = Engine(self.cfg, self.binary)

    def healthy(self):
        try:
            return self.eng.alive and not self.eng.call("list_film_rolls").result(60).is_error
        except Exception:   # noqa: BLE001
            return False

    def call(self, tool, args, label=""):
        self.calls += 1
        self.recent.append("%s %s" % (tool, json.dumps(args, default=str)[:300]))
        note = {"tool": tool, "arguments": args if len(json.dumps(args, default=str)) < 2000 else "<%d bytes>" % len(json.dumps(args, default=str)),
                "label": label}
        try:
            fut = self.eng.request("tools/call", {"name": tool, "arguments": args})
            fut.result(timeout=CALL_TIMEOUT)
            self.errors_ok += 1
        except EngineError as e:
            self.errors_ok += 1                 # an error answer is the right answer to a bad request
            if not self.eng.alive:
                self.died(note, str(e))
                return
        except Exception as e:  # noqa: BLE001 - timeout
            if type(e).__name__ == "TimeoutError":
                note["why"] = "no answer in %d s" % CALL_TIMEOUT
                note["recent"] = list(self.recent)
                self.hangs.append(note)
                self.log("HANG", note)
                self.restart(kill=True)
                return
            raise
        if not self.eng.alive:
            self.died(note, "gone after the answer")
            return
        if self.calls % 25 == 0 and not self.healthy():
            note["why"] = "stopped answering simple requests after this"
            self.died(note, note["why"])

    def died(self, note, why):
        note["why"] = why
        note["recent"] = list(self.recent)
        note["death"] = getattr(self.eng, "death_reason", "")
        self.crashes.append(note)
        self.log("CRASH", note)
        self.restart()

    def restart(self, kill=False):
        if kill:
            try:
                self.eng._proc.kill()
            except Exception:   # noqa: BLE001
                pass
        try:
            self.eng.close()
        except Exception:   # noqa: BLE001
            pass
        for attempt in range(3):
            try:
                self.start()
                return
            except EngineError as e:
                time.sleep(2)
                if attempt == 2:
                    self.log("FATAL", {"why": "the engine would not start again: %s" % e})
                    raise

    def log(self, kind, note):
        line = "%s %s\n" % (kind, json.dumps(note, default=str)[:3000])
        sys.stdout.write(line)
        sys.stdout.flush()
        with open(self.report, "a", encoding="utf-8") as f:
            f.write(line)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("engine")
    ap.add_argument("images", nargs="+")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rounds", type=int, default=30, help="random combinations per tool")
    ap.add_argument("--only", default="")
    ap.add_argument("--report", default="fuzz-report.txt")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    binary = os.path.abspath(a.engine)
    report = os.path.abspath(a.report)
    open(report, "w").close()
    base = tempfile.mkdtemp(prefix="chaos-", dir=os.environ.get("TMPDIR"))
    scratch = os.path.join(base, "w", "x", "y", "z")      # the current folder: ".." from here stays inside the scratch tree
    os.makedirs(scratch)
    os.chdir(scratch)
    folder = os.path.join(base, "photos")
    os.makedirs(folder)
    photos = []
    for i, src in enumerate(a.images):
        dst = os.path.join(folder, "p%d%s" % (i, os.path.splitext(src)[1]))
        shutil.copy(src, dst)
        photos.append(dst)
    cfg = os.path.join(base, "cfg")
    run = Runner(binary, cfg, report)
    run.eng.call("import_images", folder=folder).result(300)
    ims = run.eng.call("list_images").result(60).json
    ids = [i["imgid"] for i in ims]
    rolls = run.eng.call("list_film_rolls").result(60).json
    ctx = {"ids": ids, "photos": photos, "folder": folder, "scratch": scratch, "film": rolls[0]["film_roll"] if rolls else 1}
    tools = json.load(open(os.path.join(HERE, "..", "..", "data", "mcp_tools.json")))
    schemas = {t["name"]: t.get("inputSchema", {}) for t in tools}
    names = [n for n in list(schemas) + UNLISTED if n not in SKIP]
    if a.only:
        names = [n for n in names if n in a.only.split(",")]
    t0 = time.time()
    for name in names:
        schema = schemas.get(name, {})
        props = (schema.get("properties") or {})
        before = (len(run.crashes), len(run.hangs))
        # the whole argument list of the wrong sort
        for junk in (None, [], "x", 5, {"nope": 1}, {"imgid": ctx["ids"][0], "nope": [1] * 100}):
            run.call(name, junk, "arguments are %s" % type(junk).__name__)
        run.call(name, {}, "no arguments")
        keys = list(props) or ["imgid", "path", "folder", "name", "id", "value"]
        for k in keys:
            p = props.get(k, {}) if isinstance(props.get(k, {}), dict) else {}
            kind = p.get("type", "string")
            if isinstance(kind, list):
                kind = kind[0]
            for v in bad_values(kind, ctx):
                args = make_args(schema, ctx, rnd, 1.0)
                args[k] = v
                run.call(name, args, "%s = %s" % (k, json.dumps(v, default=str)[:60]))
            args = make_args(schema, ctx, rnd, 1.0)
            args.pop(k, None)
            run.call(name, args, "%s missing" % k)
        for r in range(a.rounds):
            args = make_args(schema, ctx, rnd, 0.6)
            for k in list(args):
                if rnd.random() < 0.25:
                    kind = (props.get(k) or {}).get("type", "string")
                    args[k] = rnd.choice(bad_values(kind if isinstance(kind, str) else "string", ctx))
            run.call(name, args, "random %d" % r)
        sys.stdout.write("%-20s done (%d crashes, %d hangs so far; %.0f s)\n" % (
            name, len(run.crashes) - before[0], len(run.hangs) - before[1], time.time() - t0))
        sys.stdout.flush()
    # an engine that went through all that still has to do its job
    ok = run.healthy() and run.eng.call("thumbnail", imgid=ids[0], size=128).result(60).image_bytes is not None
    sys.stdout.write("\n%d calls, %d crashes, %d hangs, final health: %s\n" % (run.calls, len(run.crashes), len(run.hangs), ok))
    try:
        run.eng.close()
    except Exception:   # noqa: BLE001
        pass
    shutil.rmtree(base, ignore_errors=True)
    return 1 if run.crashes or run.hangs or not ok else 0


if __name__ == "__main__":
    sys.exit(main())

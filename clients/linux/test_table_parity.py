#!/usr/bin/env python3
"""The slider tables of the three apps (and the web page) say the same thing.

usage: test_table_parity.py

Python is the source: the C# table and the web remote's table are generated from it (checked here), and the Swift table
is written by hand, so it is read and compared slider by slider: label, module, field, range, step, neutral, scale,
unit, decimals, sign, offset, the group and section each sits in, the fields written with them, and the tool-tips.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lighthouse_gtk import develop as d  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))
SWIFT = os.path.join(ROOT, "clients", "macos", "Sources", "LighthouseCore", "Develop.swift")


def split_args(text):
    out, depth, cur, quote = [], 0, "", False
    for ch in text:
        if ch == '"':
            quote = not quote
        if not quote and ch in "([":
            depth += 1
        if not quote and ch in ")]":
            depth -= 1
        if ch == "," and depth == 0 and not quote:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def swift_str(t):
    t = t.strip()
    assert t.startswith('"') and t.endswith('"'), t
    return re.sub(r"\\u\{([0-9a-fA-F]+)\}", lambda m: chr(int(m.group(1), 16)), t[1:-1].replace('\\"', '"'))


def swift_sections():
    src = open(SWIFT, encoding="utf-8").read()
    body = src[src.index("public static let sections"):src.index("public static let fixed")]
    sections, cur_sec, cur_grp = [], None, None
    for m in re.finditer(r'DevSection\(id: "([^"]+)"|DevGroup\((?:"([^"]*)"|nil)?,?|\bP\(', body):
        if m.group(0).startswith("DevSection"):
            cur_sec = {"id": m.group(1), "groups": []}
            sections.append(cur_sec)
        elif m.group(0).startswith("DevGroup"):
            cur_grp = {"title": m.group(2), "sliders": []}
            cur_sec["groups"].append(cur_grp)
        else:
            i, depth, quote = m.end(), 1, False
            j = i
            while depth:
                ch = body[j]
                if ch == '"' and body[j - 1] != "\\":
                    quote = not quote
                if not quote:
                    depth += (ch == "(") - (ch == ")")
                j += 1
            args = split_args(body[i:j - 1])
            pos = [a for a in args if not re.match(r"^[a-z]+:", a)]
            kw = {a.split(":", 1)[0]: a.split(":", 1)[1].strip() for a in args if re.match(r"^[a-z]+:", a)}
            cur_grp["sliders"].append({
                "label": swift_str(pos[0]), "op": swift_str(pos[1]), "field": swift_str(pos[2]),
                "lo": float(pos[3]), "hi": float(pos[4]),
                "step": float(kw.get("step", 1)), "neutral": float(kw.get("neutral", 0)),
                "factor": float(kw.get("factor", 1)), "unit": swift_str(kw["unit"]) if "unit" in kw else "",
                "decimals": int(kw.get("decimals", 0)), "signed": kw.get("signed", "true") == "true",
                "offset": float(kw.get("offset", 0))})
    return sections


def swift_dict(name, src):
    block = src[src.index("public static let %s" % name):]
    block = block[:block.index("\n    ]\n")]
    return {k: v for k, v in re.findall(r'"([^"]+)": \[?"?([^"\]\n]+)"?\]?,?', block)}


def main():
    problems = []
    for tool, what in (("gen_develop_cs.py", "the C# table"), ("gen_remote_sliders.py", "the web remote's table"),
                       ("gen_tracks_swift.py", "the Swift track colors")):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", tool), "--check"], capture_output=True, text=True)
        if r.returncode:
            problems.append("%s is out of date: run tools/%s (%s)" % (what, tool, (r.stdout + r.stderr).strip()[:200]))
    swift = swift_sections()
    if [s["id"] for s in swift] != [s.id for s in d.SECTIONS]:
        problems.append("sections differ: swift %s python %s" % ([s["id"] for s in swift], [s.id for s in d.SECTIONS]))
    for ss, ps in zip(swift, d.SECTIONS):
        if [g["title"] for g in ss["groups"]] != [g.title for g in ps.groups]:
            problems.append("%s: group titles differ: %s / %s" % (ps.id, [g["title"] for g in ss["groups"]], [g.title for g in ps.groups]))
        sw = [x for g in ss["groups"] for x in g["sliders"]]
        if len(sw) != len(ps.sliders):
            problems.append("%s: %d sliders in Swift, %d in Python" % (ps.id, len(sw), len(ps.sliders)))
        for a, b in zip(sw, ps.sliders):
            for f in ("label", "op", "field", "lo", "hi", "step", "neutral", "factor", "unit", "decimals", "signed", "offset"):
                va, vb = a[f], getattr(b, f)
                if va != vb:
                    problems.append("%s.%s: %s is %r in Swift, %r in Python" % (b.op, b.field, f, va, vb))
    src = open(SWIFT, encoding="utf-8").read()
    for key, want in d.EXTRA.items():
        m = re.search(r'"%s": \["([^"]+)": ([-0-9.]+)\]' % key, src[src.index("public static let extra"):])
        if not m or {m.group(1): float(m.group(2))} != want:
            problems.append("fields written with %s differ: %s / %s" % (key, m and m.groups(), want))
    for key, want in d.FIXED.items():
        if '"%s": ["%s": "%s"]' % (key, *next(iter(want.items()))) not in src:
            problems.append("fixed fields of %s differ from %s" % (key, want))
    hints = dict(re.findall(r'^\s+"([a-z]+\.[a-z_]+)": "(.*)",$', src[src.index("static let hints"):src.index("public static let sections")], re.M))
    for k, v in d.HINTS.items():
        if hints.get(k) != v:
            problems.append("tool-tip of %s differs: Swift %r / Python %r" % (k, hints.get(k), v))
    for p in problems:
        print("PROBLEM:", p)
    print("slider tables: %d sliders compared, %d problems" % (len(d.ALL), len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

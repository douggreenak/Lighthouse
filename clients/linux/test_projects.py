#!/usr/bin/env python3
"""Project files and the recent list (no display needed)."""
import json
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import projects as P  # noqa: E402


def main():
    d = tempfile.mkdtemp()
    p = P.create(os.path.join(d, "Holiday"))
    assert p.path.endswith("Holiday.lighthouse") and os.path.isfile(p.path)
    assert os.path.isdir(p.configdir) and p.configdir.endswith("Holiday.library"), p.configdir
    assert p.name == "Holiday"
    try:
        P.create(p.path)
        raise AssertionError("an existing project must not be overwritten")
    except P.ProjectError:
        pass
    q = P.load(p.path)
    assert q.name == "Holiday" and q.configdir == p.configdir
    # a project can be renamed in the file and moved with its folder
    named = P.create(os.path.join(d, "x.lighthouse"), name="Wedding, June")
    assert P.load(named.path).name == "Wedding, June"
    for bad in ('{"nope": 1}', "not json", '{"lighthouse_project": 99}',
                '{"lighthouse_project": 1, "library": "../elsewhere"}', '{"lighthouse_project": 1, "library": "/etc"}'):
        f = os.path.join(d, "bad.lighthouse")
        open(f, "w").write(bad)
        try:
            P.load(f)
            raise AssertionError("accepted %r" % bad)
        except P.ProjectError:
            pass
    try:
        P.load(os.path.join(d, "missing.lighthouse"))
        raise AssertionError
    except P.ProjectError:
        pass

    r = P.Recents(os.path.join(d, "cfg", "recent.json"))
    assert r.items() == []
    r.add(p)
    r.add(named)
    r.add(p)                                    # opened again: moves to the front, no duplicate
    assert [i["name"] for i in r.items()] == ["Holiday", "Wedding, June"]
    os.remove(named.path)                       # a project whose file is gone drops off the list
    assert [i["name"] for i in r.items()] == ["Holiday"]
    r.remove(p.path)
    assert r.items() == []
    open(r.store, "w").write("garbage")
    assert r.items() == [], "a damaged list reads as empty"
    for i in range(P.MAX_RECENT + 5):
        pr = P.create(os.path.join(d, "p%d" % i))
        r.add(pr)
    assert len(json.load(open(r.store))) == P.MAX_RECENT

    bad = os.path.join(d, "badver.lighthouse")
    for v in ('"2"', "null", "true", "[1]"):
        open(bad, "w").write('{"lighthouse_project": %s}' % v)
        try:
            P.load(bad)
            raise AssertionError("a project with version %s opened" % v)
        except P.ProjectError:
            pass                                # told, not a TypeError crash
    assert not os.path.exists(r.store + ".tmp"), "the list is written aside and renamed"

    assert P.ago(100, 130) == "just now" and P.ago(0, 300) == "5 minutes ago"
    assert P.ago(0, 3600) == "1 hour ago" and P.ago(0, 86400) == "yesterday" and P.ago(0, 86400 * 3) == "3 days ago"
    print("projects test ok")


if __name__ == "__main__":
    main()

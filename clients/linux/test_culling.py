#!/usr/bin/env python3
"""Tests for the culling plans; with an engine, also that the plans match what it does.

usage: test_culling.py [ENGINE_BINARY IMAGE]
"""
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace as P

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.culling import action_for, plan  # noqa: E402


def photo(imgid, rating=1, rejected=False, labels=()):
    return P(imgid=imgid, rating=rating, rejected=rejected, labels=list(labels))


def unit():
    assert action_for("3") == ("rating", 3) and action_for("0") == ("rating", 0)
    assert action_for("x") == action_for("X") == ("reject",)
    assert action_for("6") == ("label", "red") and action_for("9") == ("label", "blue")
    assert action_for("7") == ("label", "yellow") and action_for("8") == ("label", "green")
    assert action_for("a") is None and action_for("") is None and action_for("10") is None

    calls, after = plan([photo(1, 4, True), photo(2)], ("rating", 5))
    assert calls == [("set_rating", {"imgids": [1, 2], "rating": 5})]
    assert after == {1: (5, False, []), 2: (5, False, [])}, "stars clear a reject"

    calls, after = plan([photo(1, 3), photo(2, 2, True)], ("reject",))
    assert calls == [("set_rating", {"imgids": [1], "reject": True})], "only the ones not yet rejected"
    assert after[1] == (3, True, []) and after[2] == (2, True, []), "the stars are kept"

    calls, after = plan([photo(1, 3, True), photo(2, 3, True), photo(3, 0, True)], ("reject",))
    assert calls == [("set_rating", {"imgids": [3], "rating": 0}),
                     ("set_rating", {"imgids": [1, 2], "rating": 3})], calls
    assert all(not v[1] for v in after.values()), "everyone was rejected, so X undoes it"
    assert after[1][0] == 3

    calls, after = plan([photo(1, labels=["red"]), photo(2)], ("label", "red"))
    assert calls == [("set_color_label", {"imgids": [1, 2], "color": "red", "toggle": True})]
    assert after[1][2] == [] and after[2][2] == ["red"], "toggles per photo"


def with_engine(binary, image):
    """Apply each plan to a real library and compare with what the plan promised."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lighthouse_gtk.engine import Engine
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "p"))
        shutil.copy(image, os.path.join(tmp, "p", "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=os.path.join(tmp, "p")).result(120)

            def current():
                im = eng.call("list_images").result(30).json[0]
                return P(imgid=im["imgid"], rating=im.get("rating", 0),
                         rejected=bool(im.get("rejected")), labels=im.get("color_labels", []))

            for action in [("rating", 4), ("reject",), ("reject",), ("rating", 2), ("reject",),
                           ("label", "red"), ("label", "blue"), ("label", "red"), ("rating", 0)]:
                before = current()
                calls, after = plan([before], action)
                for tool, args in calls:
                    r = eng.call(tool, **args).result(60)
                    assert not r.is_error, (action, r.text)
                got = current()
                want = after[before.imgid]
                assert (got.rating, got.rejected, sorted(got.labels)) == \
                    (want[0], want[1], sorted(want[2])), (action, got, want)
        finally:
            eng.close()


if __name__ == "__main__":
    unit()
    if len(sys.argv) == 3:
        with_engine(sys.argv[1], sys.argv[2])
    
# the pick flag: P toggles it; all flagged means take it off
class _P:
    def __init__(self, i, flagged): self.imgid, self.rating, self.rejected, self.labels, self.flagged = i, 0, False, [], flagged
assert action_for("p") == ("flag",) and action_for("P") == ("flag",)
calls, _after = plan([_P(1, False), _P(2, True)], ("flag",))
assert calls == [("tag_images", {"imgids": [1, 2], "tags": ["Lighthouse|Flagged"], "remove": False})], calls
calls, _after = plan([_P(1, True), _P(2, True)], ("flag",))
assert calls[0][1]["remove"] is True
print("culling test ok")

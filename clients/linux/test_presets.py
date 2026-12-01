#!/usr/bin/env python3
"""Tests for presets (no display or engine needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.presets import Preset, matching, parse_list, sections, revert_call  # noqa: E402

BUILT = "_l10n_darktable|_l10n_camera styles|Canon|EOS 5D"


def test_parse():
    p = Preset.parse(BUILT)
    assert (p.title, p.group, p.built_in) == ("EOS 5D", "darktable / camera styles / Canon", True)
    q = Preset.parse("Warm look")
    assert (q.title, q.group, q.built_in) == ("Warm look", "", False)
    assert Preset.parse("Mine|Portraits|Soft").group == "Mine / Portraits"


def test_search_and_sections():
    ps = parse_list([{"name": BUILT}, {"name": "Warm look"}, {"name": ""}, {}])
    assert len(ps) == 2
    assert [p.title for p in matching(ps, " warm ")] == ["Warm look"]
    assert [p.title for p in matching(ps, "canon")] == ["EOS 5D"]    # by group too
    s = sections(ps)
    assert s[0][0] == "My presets" and s[1][0].startswith("darktable")
    assert sections(ps, "zzz") == []


def test_built_in_limit():
    many = parse_list([{"name": f"_l10n_a|_l10n_b|m{i}"} for i in range(100)])
    assert len(sections(many)[0][1]) == 40
    assert len(sections(many, "m")[0][1]) == 100


def test_revert_call():
    assert revert_call(0, [{"operation": "x"}]) == ("reset_history", {})
    tool, args = revert_call(5, [{"operation": "exposure"}])
    assert tool == "render" and args["history_end"] == 5 and args["stack"] == [{"operation": "exposure"}]
    assert revert_call(5, [])[1]["stack"], "an empty stack would change nothing"


if __name__ == "__main__":
    test_parse(); test_search_and_sections(); test_built_in_limit(); test_revert_call()
    print("presets test ok")

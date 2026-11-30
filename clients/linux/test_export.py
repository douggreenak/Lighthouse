#!/usr/bin/env python3
"""Tests for the export dialog's argument building (no display needed)."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# export.py imports GTK; the argument builder is pure, so read it without importing GTK
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "lighthouse_gtk", "export.py")).read()
func = re.search(r"def export_arguments.*?\n\n\n", src, re.S).group(0)
ns = {}
exec(func, ns)  # noqa: S102 - our own source file
export_arguments = ns["export_arguments"]

a = export_arguments([3, 4], "/out", "jpeg", 90.0, 1920)
assert a == {"imgids": [3, 4], "out_dir": "/out", "format": "jpeg", "quality": 90,
             "width": 1920, "height": 1920}, a
b = export_arguments([1], "/out", "png", None, 0)
assert b == {"imgids": [1], "out_dir": "/out", "format": "png"}, b
print("export arguments test ok")

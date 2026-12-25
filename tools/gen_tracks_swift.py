#!/usr/bin/env python3
"""Write clients/macos/Sources/LighthouseCore/TrackColors.swift, the colors of the slider tracks, from clients/linux develop.py.

usage: gen_tracks_swift.py [--check]
"""
import os
import sys

from gen_develop_cs import ROOT, load

OUT = os.path.join(ROOT, "clients", "macos", "Sources", "LighthouseCore", "TrackColors.swift")


def generate():
    out = ["// made by tools/gen_tracks_swift.py from clients/linux/lighthouse_gtk/develop.py: do not edit", "",
           "extension Develop {",
           "    /// The colors along the track of a slider that is about color, left to right, as 0xRRGGBB.",
           "    public static let tracks: [String: [UInt32]] = ["]
    out += ['        "%s": [%s],' % (key, ", ".join("0x" + c[1:] for c in colors)) for key, colors in load().TRACKS.items()]
    return "\n".join(out + ["    ]", "}", ""])


if __name__ == "__main__":
    text = generate()
    if "--check" in sys.argv:
        have = open(OUT).read() if os.path.exists(OUT) else ""
        sys.exit(0 if have == text else "%s is out of date; run tools/gen_tracks_swift.py" % os.path.relpath(OUT, ROOT))
    with open(OUT, "w", newline="\n") as f:
        f.write(text)

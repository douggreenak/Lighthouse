# Cross-platform project check

Makes a project on one computer, opens it on the others (the photos at a different path, so the film roll has to be
relinked) and compares the pictures. Needs only Python 3.8+ and the engine; `compare.py` also needs numpy and ImageMagick
and runs on one computer with the renders of all of them.

    python3 xplat.py make ENGINE PHOTOS PROJECT RENDERS     # edits, ratings, labels; renders every photo
    python3 xplat.py open ENGINE PHOTOS PROJECT RENDERS     # a project from another computer, relinked to PHOTOS
    python3 compare.py RENDERS_A RENDERS_B ...              # per photo: largest and mean difference, in levels of 255

PHOTOS is a folder holding the same files on each computer (use files that carry no `.xmp`). `edits.json` holds the seven
edit recipes (basic, heavy, local masks, curves, crop and rotate, mixed, raw) that `make` applies by file name; the sample
set is Autumn_beech, Glacier_aerial, Grand_Canyon_sunset, Peak_aerial, Sand_dunes_dawn, Snowy_ridge and a Canon R5 raw.

Result on 2026-12-21 with engine 1.0.48 on Linux, Windows 11 and macOS (Intel): nine combinations (each computer's own
project, and every project opened on the other two). Largest difference of any pixel 2 of 255, mean 0 to 0.1; ratings,
colour labels and history agree exactly.

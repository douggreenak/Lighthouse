#!/usr/bin/env python3
"""Apply Lightroom develop settings to photos already in the Lighthouse library.

usage: lr_develop.py ENGINE CONFIGDIR --folder DIR [--dry-run] [--force]
       lr_develop.py ENGINE CONFIGDIR --catalog X.lrcat [--path-map OLD=NEW] [--dry-run] [--force]

--folder reads Lightroom's XMP sidecars (name.xmp beside name.ext); --catalog reads
the develop settings stored in the catalog. Photos must be imported first. A photo
that already has edits in Lighthouse is left alone unless --force. Settings with no
slider here (tone curves, HSL, masks) are listed per photo, never dropped quietly.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from lighthouse_gtk.lr_import import (apply, apply_collections, collections_from_catalog,  # noqa: E402,F401
                                      from_catalog, from_folder)

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("engine")
    ap.add_argument("configdir")
    ap.add_argument("--folder")
    ap.add_argument("--catalog")
    ap.add_argument("--path-map")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if bool(a.folder) == bool(a.catalog):
        ap.error("give --folder or --catalog")
    pm = tuple(a.path_map.split("=", 1)) if a.path_map else None
    source = from_folder(a.folder) if a.folder else from_catalog(a.catalog, pm)
    eng = Engine(a.configdir, a.engine)
    try:
        done = apply(eng, source, a.dry_run, a.force)
        if a.catalog and not a.dry_run:
            colls, smart = collections_from_catalog(a.catalog, pm)
            done.update(apply_collections(eng, colls))
            if smart:
                print("smart collections are saved searches and were not copied: " + ", ".join(smart))
    finally:
        eng.close()
    print(", ".join("%s: %d" % (k, v) for k, v in done.items()))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Example: import a shoot, reject files under a size limit, give 5 stars to the largest few, export the keepers.

    cull_and_export.py LIBRARY_DIR SHOOT_FOLDER EXPORT_FOLDER [--keep 3]

A real script would use list_images filters, get_metadata (ISO, focal length, ...) or its own rules; this one
only shows the shape: import, list, decide, set_rating, export_images.
"""
import argparse
import os

from lighthouse_rpc import Engine


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("library")
    ap.add_argument("shoot")
    ap.add_argument("export")
    ap.add_argument("--keep", type=int, default=3)
    ap.add_argument("--min-bytes", type=int, default=1000)
    args = ap.parse_args()

    with Engine(args.library) as eng:
        eng.call("import_images", folder=args.shoot, recursive=True)
        photos = eng.call("list_images", limit=100000)
        sized = sorted(((os.path.getsize(p["path"]), p["imgid"]) for p in photos if os.path.exists(p["path"])), reverse=True)
        small = [i for size, i in sized if size < args.min_bytes]
        best = [i for _s, i in sized[:args.keep] if i not in small]
        if small:
            eng.call("set_rating", imgids=small, reject=True)
        if best:
            eng.call("set_rating", imgids=best, rating=5)
            os.makedirs(args.export, exist_ok=True)
            eng.call("export_images", imgids=best, out_dir=args.export, format="jpeg", quality=90)
        print("rejected %d, kept %d, exported to %s" % (len(small), len(best), args.export))


if __name__ == "__main__":
    main()

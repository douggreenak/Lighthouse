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
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import ALL, stack_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402
from lighthouse_gtk.lightroom import parse_lua, parse_xmp, to_values  # noqa: E402

TABLE = {s.key: s for s in ALL}
CATALOG_QUERY = """
SELECT rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension, d.text
FROM Adobe_imageDevelopSettings d
JOIN Adobe_images i ON i.id_local = d.image
JOIN AgLibraryFile f ON f.id_local = i.rootFile
JOIN AgLibraryFolder fo ON fo.id_local = f.folder
JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
"""


def from_folder(folder):
    """Yield (photo path, settings) for each Lightroom sidecar in a folder."""
    for name in sorted(os.listdir(folder)):
        stem, ext = os.path.splitext(name)
        if ext.lower() != ".xmp" or os.path.splitext(stem)[1]:
            continue                      # name.jpg.xmp is Lighthouse's own sidecar
        crs = parse_xmp(open(os.path.join(folder, name), encoding="utf-8", errors="replace").read())
        if not crs:
            continue
        for other in sorted(os.listdir(folder)):
            if os.path.splitext(other)[0] == stem and not other.lower().endswith(".xmp"):
                yield os.path.join(folder, other), crs
                break


def from_catalog(catalog, path_map):
    db = sqlite3.connect("file:%s?mode=ro" % catalog, uri=True)
    for root, rel, base, ext, text in db.execute(CATALOG_QUERY):
        folder = (root or "") + (rel or "")
        if path_map and folder.startswith(path_map[0]):
            folder = path_map[1] + folder[len(path_map[0]):]
        yield os.path.join(folder, "%s.%s" % (base, ext)), parse_lua(text or "")


def apply(eng, source, dry_run=False, force=False, out=print):
    """Apply each (path, settings) to its library photo. Returns a count by outcome."""
    ids = {os.path.realpath(i["path"]): i["imgid"]
           for i in eng.call("list_images").result(60).json}
    done = {"applied": 0, "skipped": 0, "not in library": 0, "nothing to apply": 0}
    for path, crs in source:
        imgid = ids.get(os.path.realpath(path))
        if imgid is None:
            done["not in library"] += 1
            out("not in library: " + path)
            continue
        values, unmapped = to_values(crs, TABLE)
        if unmapped:
            out("%s: no equivalent for %s" % (os.path.basename(path), ", ".join(unmapped)))
        if not values:
            done["nothing to apply"] += 1
            continue
        if not force and eng.call("get_history", imgid=imgid).result(30).json:
            done["skipped"] += 1
            out("already edited, left alone: " + os.path.basename(path))
            continue
        if not dry_run:
            stack = stack_for({**{k: s.neutral for k, s in TABLE.items()}, **values}, set())
            res = eng.call("render", input={"imgid": imgid}, width=64, height=64,
                           stack=stack).result(120)
            if res.is_error:
                out("could not apply to %s: %s" % (os.path.basename(path), res.text))
                continue
        done["applied"] += 1
    return done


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
    finally:
        eng.close()
    print(", ".join("%s: %d" % (k, v) for k, v in done.items()))


if __name__ == "__main__":
    main()

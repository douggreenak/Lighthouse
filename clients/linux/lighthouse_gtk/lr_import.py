"""Apply Lightroom develop settings to photos already in the library (sidecars or a catalog)."""
import os
import sqlite3

from .develop import ALL, stack_for
from . import curve as curve_mod
from .lightroom import parse_lua, parse_xmp, to_curves, to_values

TABLE = {s.key: s for s in ALL}
CATALOG_QUERY = """
SELECT rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension, d.text, %s
FROM Adobe_imageDevelopSettings d
JOIN Adobe_images i ON i.id_local = d.image
JOIN AgLibraryFile f ON f.id_local = i.rootFile
JOIN AgLibraryFolder fo ON fo.id_local = f.folder
JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
"""


# What the engine puts in a history by itself the first time it opens a picture (a thumbnail is
# enough): an image with only these has not been edited by anyone.
AUTO_APPLIED = frozenset({"colorin", "colorout", "gamma", "flip", "rawprepare", "demosaic", "highlights",
                          "temperature", "channelmixerrgb", "filmicrgb", "sigmoid"})


def curve_stack(crs):
    """Stack entries for the tone curves in a Lightroom edit (none for a flat curve)."""
    cs = to_curves(crs)
    ident = (curve_mod.IDENTITY, "monotone")
    full = {"rgb": ident, **{c: ident for c in curve_mod.CHANNELS[1:]}}
    for k, nodes in cs.items():
        full[k] = (nodes, "monotone")
    entries = [curve_mod.entry(full["rgb"][0], "monotone"), curve_mod.channels_entry(full)]
    return [e for e in entries if e]


def is_edited(history):
    """True when the history holds a step beyond the modules the engine applies on its own."""
    return any(h.get("operation") not in AUTO_APPLIED for h in (history or []))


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
                yield os.path.join(folder, other), crs, None
                break


def from_catalog(catalog, path_map):
    """Yield (photo path, settings, copy) per catalog entry; `copy` is None for the photo itself and the
    virtual copy's name (possibly "") for a virtual copy, which shares the master's file."""
    db = sqlite3.connect("file:%s?mode=ro" % catalog, uri=True)
    cols = {r[1] for r in db.execute("PRAGMA table_info(Adobe_images)")}
    if {"masterImage", "copyName"} <= cols:
        copy = "CASE WHEN i.masterImage IS NOT NULL AND i.masterImage != i.id_local THEN COALESCE(i.copyName, '') END"
    else:
        copy = "NULL"
    for root, rel, base, ext, text, copy_name in db.execute(CATALOG_QUERY % copy):
        folder = (root or "") + (rel or "")
        if path_map and folder.startswith(path_map[0]):
            folder = path_map[1] + folder[len(path_map[0]):]
        yield os.path.join(folder, "%s.%s" % (base, ext)), parse_lua(text or ""), copy_name


def apply(eng, source, dry_run=False, force=False, out=print):
    """Apply each (path, settings) to its library photo. Returns a count by outcome."""
    listed = eng.call("list_images").result(60).json
    ids = {os.path.realpath(i["path"]): i["imgid"] for i in listed if not i.get("version")}
    has_copies = {os.path.realpath(i["path"]) for i in listed if i.get("version")}
    done = {"applied": 0, "skipped": 0, "not in library": 0, "nothing to apply": 0, "virtual copies": 0}
    for path, crs, copy in source:
        real = os.path.realpath(path)
        imgid = ids.get(real)
        if imgid is None:
            done["not in library"] += 1
            out("not in library: " + path)
            continue
        if copy is not None:
            if real in has_copies:
                done["skipped"] += 1
                out("already has virtual copies, left alone: " + os.path.basename(path))
                continue
            values, _unmapped = to_values(crs, TABLE)
            if not values and not curve_stack(crs):
                continue
            if dry_run:
                done["virtual copies"] += 1
                continue
            made = eng.call("duplicate_image", imgid=imgid).result(30)
            if made.is_error:
                out("could not make a virtual copy of %s: %s" % (os.path.basename(path), made.text))
                continue
            imgid = made.json["imgid"]
            done["virtual copies"] += 1
        values, unmapped = to_values(crs, TABLE)
        if unmapped:
            out("%s: no equivalent for %s" % (os.path.basename(path), ", ".join(unmapped)))
        curves = curve_stack(crs)
        if not values and not curves:
            done["nothing to apply"] += 1
            continue
        if not force and copy is None and is_edited(eng.call("get_history", imgid=imgid).result(30).json):
            done["skipped"] += 1
            out("already edited, left alone: " + os.path.basename(path))
            continue
        if not dry_run:
            stack = curves + stack_for({**{k: s.neutral for k, s in TABLE.items()}, **values}, set())
            res = eng.call("render", input={"imgid": imgid}, width=64, height=64,
                           stack=stack).result(120)
            if res.is_error:
                out("could not apply to %s: %s" % (os.path.basename(path), res.text))
                continue
        done["applied"] += 1
    return done


COLLECTION_TAG = "Lightroom|Collections|"
IMAGE_PATHS = """
SELECT ci.collection, rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension
FROM AgLibraryCollectionImage ci
JOIN Adobe_images i ON i.id_local = ci.image
JOIN AgLibraryFile f ON f.id_local = i.rootFile
JOIN AgLibraryFolder fo ON fo.id_local = f.folder
JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
"""


def collections_from_catalog(catalog, path_map):
    """(collections, smart): a dict of collection path -> photo paths, and the names of the smart
    collections, which are saved searches Lightroom evaluates itself and so cannot be copied.
    A collection inside a collection set is named "Set|Collection"."""
    db = sqlite3.connect("file:%s?mode=ro" % catalog, uri=True)
    try:
        rows = db.execute("SELECT id_local, name, creationId, parent FROM AgLibraryCollection").fetchall()
        members = db.execute(IMAGE_PATHS).fetchall()
    except sqlite3.OperationalError:
        return {}, []                     # a catalog without collections
    finally:
        db.close()
    by_id = {r[0]: r for r in rows}

    def path_of(cid):
        names, seen = [], set()
        while cid in by_id and cid not in seen:
            seen.add(cid)
            names.append((by_id[cid][1] or "").replace("|", "/"))
            cid = by_id[cid][3]
        return "|".join(reversed(names))

    smart = sorted(r[1] for r in rows if "smart_collection" in (r[2] or ""))
    plain = {r[0] for r in rows if (r[2] or "") in ("com.adobe.ag.library.collection",)}
    out = {}
    for cid, root, rel, base, ext in members:
        if cid not in plain:
            continue
        folder = (root or "") + (rel or "")
        if path_map and folder.startswith(path_map[0]):
            folder = path_map[1] + folder[len(path_map[0]):]
        out.setdefault(path_of(cid), []).append(os.path.join(folder, "%s.%s" % (base, ext)))
    return out, smart


def apply_collections(eng, collections, out=print):
    """Tag each collection's photos "Lightroom|Collections|<path>". Returns the counts."""
    listed = eng.call("list_images").result(60).json
    ids = {os.path.realpath(i["path"]): i["imgid"] for i in listed if not i.get("version")}
    done = {"collections": 0, "tagged": 0, "not in library": 0}
    for name, paths in sorted(collections.items()):
        found = sorted({ids[os.path.realpath(p)] for p in paths if os.path.realpath(p) in ids})
        done["not in library"] += len(paths) - len(found)
        if not found:
            out("collection %s: none of its photos are in the library" % name)
            continue
        res = eng.call("tag_images", imgids=found, tags=[COLLECTION_TAG + name]).result(60)
        if res.is_error:
            out("could not tag %s: %s" % (name, res.text))
            continue
        done["collections"] += 1
        done["tagged"] += len(found)
    return done

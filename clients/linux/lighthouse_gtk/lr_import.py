"""Apply Lightroom develop settings to photos already in the library (sidecars or a catalog)."""
import os
import sqlite3

from .develop import ALL, stack_for
from . import curve as curve_mod
from . import lr_local
from .lightroom import parse_lua, parse_xmp, to_curves, to_values

from .restore import read_only_uri

TABLE = {s.key: s for s in ALL}
LOCAL_KEY = "_local"      # the catalog's masks and the picture's aspect, carried beside the plain settings
CATALOG_QUERY = """
SELECT rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension, d.text, %s, %s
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
    db = sqlite3.connect(read_only_uri(catalog), uri=True)
    cols = {r[1] for r in db.execute("PRAGMA table_info(Adobe_images)")}
    if {"masterImage", "copyName"} <= cols:
        copy = "CASE WHEN i.masterImage IS NOT NULL AND i.masterImage != i.id_local THEN COALESCE(i.copyName, '') END"
    else:
        copy = "NULL"
    size = "i.fileWidth, i.fileHeight" if {"fileWidth", "fileHeight"} <= cols else "NULL, NULL"
    for root, rel, base, ext, text, copy_name, width, height in db.execute(CATALOG_QUERY % (copy, size)):
        folder = (root or "") + (rel or "")
        if path_map and folder.startswith(path_map[0]):
            folder = path_map[1] + folder[len(path_map[0]):]
        crs = parse_lua(text or "")
        if "MaskGroupBasedCorrections" in (text or ""):
            crs[LOCAL_KEY] = (text, (width / height) if width and height else 1.5)
        yield os.path.join(folder, "%s.%s" % (base, ext)), crs, copy_name


def split_local(crs):
    """(local-adjustment stack entries, names not read) from a settings dict; takes the masks out of it."""
    found = crs.pop(LOCAL_KEY, None)
    crs.pop("MaskGroupBasedCorrections", None)
    if not found:
        return [], []
    adjusts, unread = lr_local.adjustments(found[0], found[1], TABLE)
    return lr_local.stack(adjusts), ["local mask " + n for n in unread]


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
        local, unread = split_local(crs)
        if copy is not None:
            if real in has_copies:
                done["skipped"] += 1
                out("already has virtual copies, left alone: " + os.path.basename(path))
                continue
            values, _unmapped = to_values(crs, TABLE)
            if not values and not curve_stack(crs) and not local:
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
        unmapped += unread
        if unmapped:
            out("%s: no equivalent for %s" % (os.path.basename(path), ", ".join(unmapped)))
        curves = curve_stack(crs)
        if not values and not curves and not local:
            done["nothing to apply"] += 1
            continue
        if not force and copy is None and is_edited(eng.call("get_history", imgid=imgid).result(30).json):
            done["skipped"] += 1
            out("already edited, left alone: " + os.path.basename(path))
            continue
        if not dry_run:
            stack = curves + stack_for({**{k: s.neutral for k, s in TABLE.items()}, **values}, set()) + local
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


# Lightroom's smart collections are saved searches. The ones whose rules Lighthouse can evaluate are run when
# the catalog is imported and kept as ordinary collections (a snapshot; they do not update by themselves).
SMART_IMAGES = """
SELECT i.id_local, i.rating, i.colorLabels, i.pick, i.captureTime, i.touchTime, i.fileFormat,
       (SELECT COUNT(*) FROM AgLibraryKeywordImage k WHERE k.image = i.id_local),
       rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension
FROM Adobe_images i
JOIN AgLibraryFile f ON f.id_local = i.rootFile
JOIN AgLibraryFolder fo ON fo.id_local = f.folder
JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
"""
LABELS = {1: "Red", 2: "Yellow", 3: "Green", 4: "Blue", 5: "Purple"}
VIDEO = {"MOV", "MP4", "M4V", "AVI", "MTS", "MPG", "MPEG", "3GP", "VIDEO"}
UNIT_DAYS = {"days": 1, "weeks": 7, "months": 30.44, "years": 365.25}
LIGHTROOM_EPOCH = 978307200            # 2001-01-01 in Unix time; touchTime counts seconds from it


def parse_rules(text):
    """(rules, combine) from a smart collection's Lua table, or None when it has anything but simple rules:
    each rule is a dict with criteria, operation, value and value_units (all strings or numbers)."""
    import re
    body = text.split("=", 1)[1] if "=" in text else text
    rules = []
    for block in re.findall(r"\{([^{}]*)\}", body):
        fields = dict(re.findall(r'(\w+)\s*=\s*("[^"]*"|[-\d.]+)', block))
        if "criteria" not in fields:
            continue
        rules.append({k: (v[1:-1] if v.startswith('"') else float(v)) for k, v in fields.items()})
    m = re.search(r'combine\s*=\s*"(\w+)"', body)
    # a rule group inside a rule group is not read
    if body.count("{") > 1 + len(rules):
        return None
    return rules, (m.group(1) if m else "intersect")


def _compare(have, op, want):
    return {"==": have == want, "!=": have != want, ">": have > want, ">=": have >= want,
            "<": have < want, "<=": have <= want}.get(op)


def rule_matches(rule, img, now):
    """True or False for one rule on one image row (a dict), or None when the rule is not understood."""
    crit, op, val = rule.get("criteria"), rule.get("operation"), rule.get("value")
    if crit == "rating":
        return _compare(float(img["rating"] or 0), op, float(val)) if val is not None else None
    if crit == "labelColor":
        return _compare((img["label"] or ""), op, LABELS.get(int(val), "")) if op in ("==", "!=") and val is not None else None
    if crit == "pick":
        return _compare(float(img["pick"] or 0), op, float(val)) if val is not None else None
    if crit == "keywords":
        return {"empty": img["keywords"] == 0, "notEmpty": img["keywords"] > 0}.get(op)
    if crit == "fileFormat" and op in ("==", "!=") and isinstance(val, str):
        fmt = (img["format"] or "").upper()
        same = fmt in VIDEO if val.upper() == "VIDEO" else fmt == val.upper()
        return same if op == "==" else not same
    if crit in ("captureTime", "touchTime") and op == "inLast" and val is not None:
        days = UNIT_DAYS.get(rule.get("value_units"))
        when = img["capture"] if crit == "captureTime" else img["touch"]
        if days is None or when is None:
            return None if days is None else False
        return now - days * 86400 * float(val) <= when <= now
    return None


def smart_members(rules_text, images, now):
    """The image ids a smart collection holds, or None when its rules are beyond this evaluator."""
    parsed = parse_rules(rules_text)
    if not parsed or not parsed[0]:
        return None
    rules, combine = parsed
    found = []
    for img in images:
        verdicts = [rule_matches(r, img, now) for r in rules]
        if any(v is None for v in verdicts):
            return None
        if (all(verdicts) if combine != "union" else any(verdicts)):
            found.append(img["id"])
    return found


def collections_from_catalog(catalog, path_map):
    """(collections, smart): a dict of collection path -> photo paths, and the names of the smart collections
    that could not be copied. A smart collection whose rules are understood is evaluated now and kept as an
    ordinary collection. A collection inside a collection set is named "Set|Collection"."""
    db = sqlite3.connect(read_only_uri(catalog), uri=True)
    try:
        rows = db.execute("SELECT id_local, name, creationId, parent FROM AgLibraryCollection").fetchall()
        members = db.execute(IMAGE_PATHS).fetchall()
    except sqlite3.OperationalError:
        db.close()
        return {}, []                     # a catalog without collections
    try:
        contents = dict(db.execute("SELECT collection, content FROM AgLibraryCollectionContent").fetchall())
        images = db.execute(SMART_IMAGES).fetchall()
    except sqlite3.OperationalError:
        contents, images = {}, []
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

    plain = {r[0] for r in rows if (r[2] or "") in ("com.adobe.ag.library.collection",)}
    out = {}

    def where(root, rel, base, ext):
        folder = (root or "") + (rel or "")
        if path_map and folder.startswith(path_map[0]):
            folder = path_map[1] + folder[len(path_map[0]):]
        return os.path.join(folder, "%s.%s" % (base, ext))

    def unix(when):                       # a catalog's capture time is local ISO text; seconds are enough here
        import datetime
        try:
            return datetime.datetime.fromisoformat(when).timestamp()
        except (TypeError, ValueError):
            return None

    rows_img = [{"id": r[0], "rating": r[1], "label": r[2], "pick": r[3], "capture": unix(r[4]),
                 "touch": (r[5] + LIGHTROOM_EPOCH) if r[5] is not None else None, "format": r[6], "keywords": r[7],
                 "path": where(*r[8:12])} for r in images]
    by_img = {r["id"]: r for r in rows_img}
    import time
    smart = []
    for r in sorted((r for r in rows if "smart_collection" in (r[2] or "")), key=lambda r: r[1] or ""):
        ids = smart_members(contents.get(r[0]) or "", rows_img, time.time())
        if ids is None:
            smart.append(r[1])
        else:
            out[path_of(r[0])] = [by_img[i]["path"] for i in ids]
    for cid, root, rel, base, ext in members:
        if cid not in plain:
            continue
        out.setdefault(path_of(cid), []).append(where(root, rel, base, ext))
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

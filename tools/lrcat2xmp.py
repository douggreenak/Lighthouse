#!/usr/bin/env python3
"""Write XMP sidecars from a Lightroom Classic catalog (.lrcat).

For every photo in the catalog this writes "<photo>.<ext>.xmp" next to the
file with the star rating, color label, reject flag and keywords, which
Lighthouse (darktable) reads when the folder is imported. Develop settings
are not converted. Existing sidecars are never overwritten.

usage: lrcat2xmp.py catalog.lrcat [--dry-run] [--path-map OLD=NEW]
       lrcat2xmp.py --self-test

--path-map rewrites the start of the stored folder path, for catalogs whose
photos have moved or that were made on another operating system.

The catalog is opened read-only. The table and column names are taken from
Lightroom's SQLite schema as documented by third-party tools; this has only
been tested against a synthetic catalog.
"""
import argparse
import os
import sqlite3
import sys
import tempfile
from xml.sax.saxutils import escape, quoteattr

QUERY = """
SELECT i.id_local, i.rating, i.colorLabels, i.pick,
       rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension
FROM Adobe_images i
JOIN AgLibraryFile f ON f.id_local = i.rootFile
JOIN AgLibraryFolder fo ON fo.id_local = f.folder
JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
"""

KEYWORDS = """
SELECT k.name FROM AgLibraryKeywordImage ki
JOIN AgLibraryKeyword k ON k.id_local = ki.tag
WHERE ki.image = ?
"""

LABELS = {"red", "yellow", "green", "blue", "purple"}


def sidecar(rating, label, keywords):
    attrs = ""
    if rating is not None:
        attrs += " xmp:Rating=%s" % quoteattr(str(rating))
    if label:
        attrs += " xmp:Label=%s" % quoteattr(label)
    subject = ""
    if keywords:
        subject = "<dc:subject><rdf:Bag>%s</rdf:Bag></dc:subject>" % "".join(
            "<rdf:li>%s</rdf:li>" % escape(k) for k in keywords)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/"%s>%s</rdf:Description>'
        '</rdf:RDF></x:xmpmeta>\n' % (attrs, subject))


def convert(catalog, dry_run, path_map):
    db = sqlite3.connect("file:%s?mode=ro" % catalog, uri=True)
    written = skipped = missing = 0
    for image_id, rating, labels, pick, root, rel, base, ext in db.execute(QUERY).fetchall():
        folder = (root or "") + (rel or "")
        if path_map:
            old, new = path_map
            if folder.startswith(old):
                folder = new + folder[len(old):]
        path = os.path.join(folder, "%s.%s" % (base, ext))
        out = path + ".xmp"
        if not os.path.exists(path):
            missing += 1
            continue
        if os.path.exists(out):
            skipped += 1
            continue
        stars = int(rating) if rating is not None else None
        if pick is not None and int(pick) == -1:
            stars = -1
        label = (labels or "").strip().capitalize()
        label = label if label.lower() in LABELS else None
        keywords = [r[0] for r in db.execute(KEYWORDS, (image_id,)) if r[0]]
        if stars is None and not label and not keywords:
            continue
        if not dry_run:
            with open(out, "w", encoding="utf-8") as f:
                f.write(sidecar(stars, label, keywords))
        written += 1
    print("sidecars %s: %d, already present: %d, photo not found: %d"
          % ("to write" if dry_run else "written", written, skipped, missing))


def self_test():
    with tempfile.TemporaryDirectory() as d:
        photos = os.path.join(d, "photos") + os.sep
        os.makedirs(photos)
        open(os.path.join(photos, "a.jpg"), "w").close()
        cat = os.path.join(d, "t.lrcat")
        db = sqlite3.connect(cat)
        db.executescript("""
        CREATE TABLE AgLibraryRootFolder(id_local INTEGER PRIMARY KEY, absolutePath TEXT);
        CREATE TABLE AgLibraryFolder(id_local INTEGER PRIMARY KEY, pathFromRoot TEXT, rootFolder INT);
        CREATE TABLE AgLibraryFile(id_local INTEGER PRIMARY KEY, baseName TEXT, extension TEXT, folder INT);
        CREATE TABLE Adobe_images(id_local INTEGER PRIMARY KEY, rating REAL, colorLabels TEXT, pick REAL, rootFile INT);
        CREATE TABLE AgLibraryKeyword(id_local INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE AgLibraryKeywordImage(id_local INTEGER PRIMARY KEY, image INT, tag INT);
        """)
        db.execute("INSERT INTO AgLibraryRootFolder VALUES (1, ?)", (photos,))
        db.execute("INSERT INTO AgLibraryFolder VALUES (1, '', 1)")
        db.execute("INSERT INTO AgLibraryFile VALUES (1, 'a', 'jpg', 1)")
        db.execute("INSERT INTO Adobe_images VALUES (1, 4, 'Red', 0, 1)")
        db.execute("INSERT INTO AgLibraryKeyword VALUES (1, 'sea & sky')")
        db.execute("INSERT INTO AgLibraryKeywordImage VALUES (1, 1, 1)")
        db.commit()
        db.close()
        convert(cat, False, None)
        text = open(os.path.join(photos, "a.jpg.xmp"), encoding="utf-8").read()
        import xml.dom.minidom
        xml.dom.minidom.parseString(text)
        assert 'xmp:Rating="4"' in text and 'xmp:Label="Red"' in text and "sea &amp; sky" in text, text
        convert(cat, False, None)  # second run must not overwrite
    print("self-test ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog", nargs="?")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--path-map", metavar="OLD=NEW")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.catalog:
        ap.error("catalog required")
    pm = tuple(a.path_map.split("=", 1)) if a.path_map else None
    convert(a.catalog, a.dry_run, pm)


if __name__ == "__main__":
    sys.exit(main())

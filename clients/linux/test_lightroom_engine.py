#!/usr/bin/env python3
"""Lightroom settings applied to a real library, from a sidecar and from a catalog.

usage: test_lightroom_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lr_develop  # noqa: E402
from lighthouse_gtk.develop import neutral_values, values_from_history  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

XMP = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:Description xmlns:crs="x" crs:Exposure2012="+0.70"'
       ' crs:Vibrance="+30" crs:HueAdjustmentRed="+10"/></x:xmpmeta>')


def edits(eng, imgid):
    return values_from_history(eng.call("get_history", imgid=imgid).result(30).json)


def main(binary, image):
    # Windows will not delete a catalog the reader still has open
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        photos = os.path.join(tmp, "p") + os.sep
        os.makedirs(photos)
        for n in ("a.jpg", "b.jpg", "c.jpg"):
            shutil.copy(image, photos + n)
        with open(photos + "a.xmp", "w") as f:        # Lightroom's sidecar for a.jpg
            f.write(XMP)
        cat = os.path.join(tmp, "t.lrcat")
        db = sqlite3.connect(cat)
        db.executescript("""
        CREATE TABLE AgLibraryRootFolder(id_local INTEGER PRIMARY KEY, absolutePath TEXT);
        CREATE TABLE AgLibraryFolder(id_local INTEGER PRIMARY KEY, pathFromRoot TEXT, rootFolder INT);
        CREATE TABLE AgLibraryFile(id_local INTEGER PRIMARY KEY, baseName TEXT, extension TEXT, folder INT);
        CREATE TABLE Adobe_images(id_local INTEGER PRIMARY KEY, rootFile INT, masterImage INT, copyName TEXT);
        CREATE TABLE Adobe_imageDevelopSettings(id_local INTEGER PRIMARY KEY, image INT, text TEXT);
        """)
        db.execute("INSERT INTO AgLibraryRootFolder VALUES (1, ?)", (photos,))
        db.execute("INSERT INTO AgLibraryFolder VALUES (1, '', 1)")
        db.execute("INSERT INTO AgLibraryFile VALUES (1, 'b', 'jpg', 1)")
        db.execute("INSERT INTO AgLibraryFile VALUES (2, 'c', 'jpg', 1)")
        db.execute("INSERT INTO Adobe_images VALUES (1, 1, NULL, NULL)")
        db.execute("INSERT INTO Adobe_images VALUES (2, 2, NULL, NULL)")
        db.execute("INSERT INTO Adobe_images VALUES (3, 1, 1, 'Copy 1')")
        db.execute("INSERT INTO Adobe_imageDevelopSettings VALUES (3, 3, ?)", ('s = { Exposure2012 = 1.5, }',))
        db.execute("INSERT INTO Adobe_imageDevelopSettings VALUES (1, 1, ?)",
                   ('s = { Exposure2012 = -0.5, Shadows2012 = 30, ToneCurvePV2012 = { 0, 0, }, }',))
        db.execute("INSERT INTO Adobe_imageDevelopSettings VALUES (2, 2, ?)", ('s = { Contrast2012 = 0, ToneCurvePV2012Green = { 0, 0, 128, 170, 255, 255, }, }',))
        db.executescript("""
        CREATE TABLE AgLibraryCollection(id_local INTEGER PRIMARY KEY, name TEXT, creationId TEXT, parent INT);
        CREATE TABLE AgLibraryCollectionImage(id_local INTEGER PRIMARY KEY, collection INT, image INT);
        INSERT INTO AgLibraryCollection VALUES (1, 'Trips', 'com.adobe.ag.library.group', NULL);
        INSERT INTO AgLibraryCollection VALUES (2, 'Iceland', 'com.adobe.ag.library.collection', 1);
        INSERT INTO AgLibraryCollection VALUES (3, 'Best', 'com.adobe.ag.library.smart_collection', NULL);
        INSERT INTO AgLibraryCollection VALUES (4, 'Family', 'com.adobe.ag.library.collection', NULL);
        INSERT INTO AgLibraryCollectionImage VALUES (1, 2, 1);
        INSERT INTO AgLibraryCollectionImage VALUES (2, 2, 2);
        INSERT INTO AgLibraryCollectionImage VALUES (3, 4, 2);
        INSERT INTO AgLibraryCollectionImage VALUES (4, 3, 1);
        """)
        db.commit()
        db.close()

        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=photos).result(120)
            ids = {os.path.basename(i["path"]): i["imgid"]
                   for i in eng.call("list_images").result(30).json}
            log = []
            r = lr_develop.apply(eng, lr_develop.from_folder(photos), out=log.append)
            assert r["applied"] == 1, r
            v = edits(eng, ids["a.jpg"])
            assert abs(v["exposure.exposure"] - 0.7) < 0.01 and abs(v["colorbalancergb.vibrance"] - 30) < 0.6
            assert abs(v["colorequal.hue_red"] - 10) < 0.6, v

            r = lr_develop.apply(eng, lr_develop.from_catalog(cat, None), out=log.append)
            assert r["applied"] == 3 and r["nothing to apply"] == 0 and r["virtual copies"] == 1, r
            v = edits(eng, ids["b.jpg"])
            assert abs(v["exposure.exposure"] + 0.5) < 0.01 and abs(v["shadhi.shadows"] - 30) < 0.6
            assert edits(eng, ids["c.jpg"]) == neutral_values()
            from lighthouse_gtk import curve as cm
            hist = eng.call("get_history", imgid=ids["c.jpg"]).result(30).json
            chans = cm.channels_from_history(hist)
            assert abs(chans["green"][0][1][1] - 170 / 255) < 1e-4 and chans["red"][0] == cm.IDENTITY, chans
            copies = [i for i in eng.call("list_images").result(30).json if i.get("version")]
            assert len(copies) == 1 and copies[0]["path"].endswith("b.jpg"), copies
            assert abs(edits(eng, copies[0]["imgid"])["exposure.exposure"] - 1.5) < 0.01
            r = lr_develop.apply(eng, lr_develop.from_catalog(cat, None), out=log.append)
            assert r["virtual copies"] == 0, r       # a second import does not pile up copies

            colls, smart = lr_develop.collections_from_catalog(cat, None)
            assert sorted(colls) == ["Family", "Trips|Iceland"] and smart == ["Best"], (colls, smart)
            r = lr_develop.apply_collections(eng, colls, out=log.append)
            assert r == {"collections": 2, "tagged": 3, "not in library": 0}, r
            tagged = eng.call("list_images", tag="Lightroom|Collections|Trips").result(30).json
            assert sorted(os.path.basename(i["path"]) for i in tagged) == ["b.jpg", "c.jpg"], tagged

            # a second run must not touch photos that now have edits
            r = lr_develop.apply(eng, lr_develop.from_folder(photos), out=log.append)
            assert r["skipped"] == 1 and r["applied"] == 0, r
        finally:
            eng.close()
    print("lightroom engine test ok")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

#!/usr/bin/env python3
"""Feed the engine damaged and hostile files and see whether it survives them.

Makes a folder of bad files from good ones (cut off at many places, bytes flipped, zero length, noise under a photo's name,
headers claiming a gigantic size, a broken sidecar, a folder or a pipe or a link loop named like a photo, a file that cannot be
read) and, for each: imports it, asks for thumbnails, a preview, an export, its metadata and statistics. The engine must go on
answering and no request may go unanswered; a crash or a hang is written to the report with the file that caused it and the
file is kept in --keep for a closer look.

usage: fuzz_files.py ENGINE_BINARY GOOD_FILE [GOOD_FILE ...] [--seed N] [--per-file N] [--report FILE] [--keep DIR]
"""
import argparse
import os
import random
import shutil
import struct
import sys
import tempfile
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fuzz_engine as F  # noqa: E402


def png_bomb(path, w, h):
    """A valid PNG header and one small data chunk, that says the picture is w by h."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(b"\x00" * 100)) + chunk(b"IEND", b""))


def jpeg_resize_header(src, dst, w, h):
    """The photo with the width and height in its first frame header replaced."""
    b = bytearray(open(src, "rb").read())
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            b[i + 5:i + 9] = struct.pack(">HH", h, w)
            break
        if m == 0xD8 or 0xD0 <= m <= 0xD7 or m == 0x01:
            i += 2
            continue
        i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    open(dst, "wb").write(bytes(b))


def make_corpus(folder, goods, rnd, per_file):
    made = []

    def add(name, data=None, src=None):
        p = os.path.join(folder, name)
        if src:
            shutil.copy(src, p)
        else:
            with open(p, "wb") as f:
                f.write(data)
        made.append(p)
        return p

    for src in goods:
        base, ext = os.path.splitext(os.path.basename(src))
        data = open(src, "rb").read()
        n = len(data)
        add("zero_%s%s" % (base, ext), b"")
        add("one_%s%s" % (base, ext), data[:1])
        add("sig_%s%s" % (base, ext), data[:16])
        for k in range(per_file):
            cut = rnd.choice([rnd.randint(2, 200), rnd.randint(200, 20000), rnd.randint(20000, max(20001, n - 1)), n - 1, n - rnd.randint(2, 4096)])
            cut = max(1, min(cut, n - 1))
            add("cut%d_%s%s" % (k, base, ext), data[:cut])
        for k in range(per_file):
            b = bytearray(data)
            how = rnd.choice(["few", "many", "head", "zero-run", "ff-run"])
            if how == "few":
                for _ in range(rnd.randint(1, 8)):
                    b[rnd.randrange(n)] = rnd.randrange(256)
            elif how == "many":
                for _ in range(rnd.randint(100, 5000)):
                    b[rnd.randrange(n)] = rnd.randrange(256)
            elif how == "head":                       # the part with sizes, offsets and tags
                for _ in range(rnd.randint(1, 30)):
                    b[rnd.randrange(min(n, 4096))] = rnd.randrange(256)
            else:
                at = rnd.randrange(n)
                ln = rnd.randint(16, 8192)
                b[at:at + ln] = (b"\x00" if how == "zero-run" else b"\xff") * len(b[at:at + ln])
            add("flip%d_%s%s" % (k, base, ext), bytes(b))
        add("noise_%s%s" % (base, ext), bytes(rnd.randrange(256) for _ in range(5000)))
        add("text_%s%s" % (base, ext), b"this is not a photo\n" * 50)
        add("html_%s%s" % (base, ext), b"<html><body>hello</body></html>")
        # a photo under another kind's name, and another kind's start on this one
        add("as_png_%s.png" % base, data)
        add("as_cr3_%s.cr3" % base, data)
        add("as_dng_%s.dng" % base, data)
        add("as_tif_%s.tif" % base, data)
        add("as_heic_%s.heic" % base, data)
        add("as_mp4_%s.mp4" % base, data)
        add("noext_%s" % base, data)
        add("UPPER_%s%s" % (base.upper(), ext.upper()), data)
        add("sp ace & ünï-%s%s" % (base, ext), data)
        add(("long_" + "x" * 200 + "_" + base)[:230] + ext, data)
        # sidecars of every kind of broken
        p = add("sc_trunc_%s%s" % (base, ext), data)
        open(p + ".xmp", "wb").write(b'<?xml version="1.0"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description')
        p = add("sc_bin_%s%s" % (base, ext), data)
        open(p + ".xmp", "wb").write(bytes(rnd.randrange(256) for _ in range(3000)))
        p = add("sc_xxe_%s%s" % (base, ext), data)
        open(p + ".xmp", "w").write('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmp:Rating="&a;" xmlns:xmp="http://ns.adobe.com/xap/1.0/"/></rdf:RDF></x:xmpmeta>')
        p = add("sc_huge_%s%s" % (base, ext), data)
        open(p + ".xmp", "w").write('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description>' + "<a>" * 200000 + "</rdf:Description></rdf:RDF></x:xmpmeta>")
        p = add("sc_hist_%s%s" % (base, ext), data)       # a history that names modules and params that are not there
        open(p + ".xmp", "w").write('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:darktable="http://darktable.sf.net/" darktable:xmp_version="5" darktable:history_end="3"><darktable:history><rdf:Seq><rdf:li darktable:num="0" darktable:operation="nonesuch" darktable:enabled="1" darktable:modversion="9" darktable:params="00ff" darktable:multi_priority="0" darktable:multi_name=""/><rdf:li darktable:num="1" darktable:operation="exposure" darktable:enabled="1" darktable:modversion="6" darktable:params="zz" darktable:multi_priority="-5" darktable:multi_name=""/><rdf:li darktable:num="2" darktable:operation="colorin" darktable:enabled="1" darktable:modversion="1" darktable:params="" darktable:multi_priority="99999" darktable:multi_name=""/></rdf:Seq></darktable:history></rdf:Description></rdf:RDF></x:xmpmeta>')
        if ext.lower() in (".jpg", ".jpeg"):
            for (w, h) in ((65535, 65535), (1, 65535), (0, 0), (30000, 2), (65535, 1)):
                jpeg_resize_header(src, os.path.join(folder, "dim%dx%d_%s%s" % (w, h, base, ext)), w, h)
                made.append(os.path.join(folder, "dim%dx%d_%s%s" % (w, h, base, ext)))
    for (w, h) in ((2 ** 31 - 1, 2 ** 31 - 1), (100000, 100000), (65535, 65535), (1, 2 ** 31 - 1), (0, 0), (30000, 30000)):
        p = os.path.join(folder, "bomb_%dx%d.png" % (w, h))
        png_bomb(p, w, h)
        made.append(p)
    # things that are not files
    os.mkdir(os.path.join(folder, "dir_named.jpg"))
    made.append(os.path.join(folder, "dir_named.jpg"))
    os.symlink("loop_b.jpg", os.path.join(folder, "loop_a.jpg"))
    os.symlink("loop_a.jpg", os.path.join(folder, "loop_b.jpg"))
    made += [os.path.join(folder, "loop_a.jpg"), os.path.join(folder, "loop_b.jpg")]
    os.symlink("does_not_exist.jpg", os.path.join(folder, "dangling.jpg"))
    made.append(os.path.join(folder, "dangling.jpg"))
    if os.path.exists("/dev/zero"):
        os.symlink("/dev/zero", os.path.join(folder, "devzero.jpg"))
        made.append(os.path.join(folder, "devzero.jpg"))
    try:
        os.mkfifo(os.path.join(folder, "pipe.jpg"))
        made.append(os.path.join(folder, "pipe.jpg"))
    except OSError:
        pass
    p = add("unreadable.jpg", open(goods[0], "rb").read())
    os.chmod(p, 0)
    return made


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("engine")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--per-file", type=int, default=6)
    ap.add_argument("--report", default="fuzz-files-report.txt")
    ap.add_argument("--keep", default="")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    a.files = [os.path.abspath(x) for x in a.files]
    a.engine = os.path.abspath(a.engine)
    a.keep = os.path.abspath(a.keep) if a.keep else ""
    report = os.path.abspath(a.report)
    open(report, "w").close()
    base = tempfile.mkdtemp(prefix="chaosf-", dir=os.environ.get("TMPDIR"))
    folder = os.path.join(base, "bad")
    os.makedirs(folder)
    scratch = os.path.join(base, "out")
    os.makedirs(scratch)
    os.chdir(scratch)
    made = make_corpus(folder, [os.path.abspath(x) for x in a.files], rnd, a.per_file)
    run = F.Runner(os.path.abspath(a.engine), os.path.join(base, "cfg"), report)
    keep = os.path.abspath(a.keep) if a.keep else None
    if keep:
        os.makedirs(keep, exist_ok=True)

    def note_bad(path, n_before):
        if keep and (len(run.crashes) + len(run.hangs)) > n_before and os.path.exists(path):
            try:
                os.chmod(path, 0o644)
                shutil.copy(path, keep)
                if os.path.exists(path + ".xmp"):
                    shutil.copy(path + ".xmp", keep)
            except OSError:
                pass

    t0 = time.time()
    for i, path in enumerate(made):
        n0 = len(run.crashes) + len(run.hangs)
        name = os.path.basename(path)
        run.call("import_images", {"paths": [path]}, "import %s" % name)
        # the whole folder at once the first time round is tried below; here the id of this one file
        try:
            ims = run.eng.call("list_images", limit=0).result(60).json
        except Exception:   # noqa: BLE001
            ims = []
        ids = [x["imgid"] for x in ims if os.path.basename(x["path"]) == os.path.basename(path)]
        for imgid in ids[:1]:
            run.call("thumbnail", {"imgid": imgid, "size": 128}, "thumbnail %s" % name)
            run.call("thumbnail", {"imgid": imgid, "size": 256, "quick": True}, "quick look %s" % name)
            run.call("preview", {"imgid": imgid, "size": 800}, "preview %s" % name)
            run.call("preview", {"imgid": imgid, "size": 1600, "format": "jpeg"}, "preview jpeg %s" % name)
            run.call("get_metadata", {"imgid": imgid}, "metadata %s" % name)
            run.call("image_stats", {"input": {"imgid": imgid}, "width": 64, "height": 64}, "stats %s" % name)
            run.call("render", {"input": {"imgid": imgid}, "width": 300, "height": 300}, "render %s" % name)
            run.call("export_images", {"imgids": [imgid], "out_dir": scratch, "format": "jpeg", "width": 400, "height": 400}, "export %s" % name)
            run.call("get_history", {"imgid": imgid}, "history %s" % name)
            run.call("set_rating", {"imgids": [imgid], "rating": 3}, "rate %s" % name)
            run.call("duplicate_image", {"imgid": imgid}, "duplicate %s" % name)
        note_bad(path, n0)
        if (i + 1) % 25 == 0:
            sys.stdout.write("%d/%d files (%.0f s): %d crashes, %d hangs\n" % (i + 1, len(made), time.time() - t0, len(run.crashes), len(run.hangs)))
            sys.stdout.flush()
    # the whole folder in one import, which is how a user meets them
    n0 = len(run.crashes) + len(run.hangs)
    run.call("import_images", {"folder": folder, "recursive": True}, "import the whole folder")
    ok = run.healthy()
    sys.stdout.write("\n%d files, %d calls, %d crashes, %d hangs, final health: %s\n" % (len(made), run.calls, len(run.crashes), len(run.hangs), ok))
    try:
        run.eng.close()
    except Exception:   # noqa: BLE001
        pass
    try:
        os.chmod(os.path.join(folder, "unreadable.jpg"), 0o644)
    except OSError:
        pass
    shutil.rmtree(base, ignore_errors=True)
    return 1 if run.crashes or run.hangs or not ok else 0


if __name__ == "__main__":
    sys.exit(main())

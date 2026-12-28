#!/usr/bin/env python3
"""The engine when the folder of the photos goes away and comes back: a share that is disconnected, and (where bindfs is
installed) one that stops answering. Usage: test_share_offline.py ENGINE PHOTO.jpg"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["LIGHTHOUSE_ENGINE"] = sys.argv[1]
os.environ.setdefault("LIGHTHOUSE_REACH_MS", "1500")
from lighthouse_gtk.engine import Engine  # noqa: E402

photo = sys.argv[2]
work = tempfile.mkdtemp(prefix="lh-share-")
fails = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(label)


def call(engine, tool, **args):
    return engine.call(tool, **args).result(60)


def make(folder, names):
    os.makedirs(folder)
    for n in names:
        shutil.copy(photo, os.path.join(folder, n))


def exposure(engine, imgid):
    for h in reversed(call(engine, "get_history", imgid=imgid).json):
        if h["operation"] == "exposure":
            return h["fields"]["exposure"]
    return None


def away(engine):
    """Folders under one parent are moved, which is a disconnected share and then a remap."""
    old, new = os.path.join(work, "old"), os.path.join(work, "new")
    make(os.path.join(old, "Trips", "Alaska"), ["a1.jpg", "a2.jpg"])
    make(os.path.join(old, "Trips", "Utah"), ["u1.jpg"])
    make(os.path.join(old, "Weddings"), ["w1.jpg"])
    for name in ("Trips/Alaska", "Trips/Utah", "Weddings"):
        call(engine, "import_images", folder=os.path.join(old, name))
    ids = [i["imgid"] for i in call(engine, "list_images").json]
    a = ids[0]
    check("thumbnail while there", not call(engine, "thumbnail", imgid=a, size=200).is_error)
    check("all folders ok", [r["state"] for r in call(engine, "folder_status").json] == ["ok"] * 3)

    os.rename(old, old + ".unplugged")
    os.makedirs(old)  # an unmounted share leaves an empty mount folder
    states = [r["state"] for r in call(engine, "folder_status").json]
    check("all folders offline", states == ["offline"] * 3, states)
    check("the thumbnail made before is still shown", not call(engine, "thumbnail", imgid=a, size=200).is_error)
    check("another size uses it too", not call(engine, "thumbnail", imgid=a, size=256).is_error)
    res = call(engine, "preview", imgid=a, size=400)
    check("preview says why", res.is_error and res.text.startswith("offline:"), res.text)
    res = call(engine, "export_images", imgids=ids[:2], out_dir=work)
    check("export says why and how many", res.is_error and "2 of 2" in res.text, res.text)
    check("rating still works", not call(engine, "set_rating", imgids=[a], rating=3).is_error)
    res = call(engine, "commit_edit", imgid=a, stack=[{"operation": "exposure", "params": {"exposure": 0.75}}])
    check("an edit is kept", not res.is_error and res.json.get("deferred"), res.text)
    res = call(engine, "render", input={"imgid": ids[1]}, width=64, height=64,
               stack=[{"operation": "exposure", "params": {"exposure": -0.5}}])
    check("an edit saved the editor's way is kept too", not res.is_error and res.json.get("deferred"), res.text)
    missing = call(engine, "check_library").json["missing"]
    check("check_library marks them offline", len(missing) == 4 and all(m.get("offline") for m in missing), missing)

    os.rmdir(old)
    os.rename(old + ".unplugged", old)
    check("folders ok again", [r["state"] for r in call(engine, "folder_status").json] == ["ok"] * 3)
    check("the kept edit was applied", abs((exposure(engine, a) or 0) - 0.75) < 1e-4, exposure(engine, a))
    check("and so was the editor's", abs((exposure(engine, ids[1]) or 0) + 0.5) < 1e-4, exposure(engine, ids[1]))
    check("preview works again", not call(engine, "preview", imgid=a, size=400).is_error)

    # the share is now somewhere else: finding one folder finds the ones that moved with it
    os.makedirs(new)
    os.rename(os.path.join(old, "Trips"), os.path.join(new, "Trips"))
    os.rename(os.path.join(old, "Weddings"), os.path.join(new, "Weddings"))
    rolls = call(engine, "folder_status").json
    first = next(r for r in rolls if r["folder"].endswith("Alaska"))
    res = call(engine, "relink_film_roll", film_roll=first["film_roll"], folder=os.path.join(new, "Trips", "Alaska"))
    check("relink", not res.is_error and len(res.json["also"]) == 2, res.text)
    rolls = call(engine, "folder_status").json
    check("all found", all(r["state"] == "ok" and r["folder"].startswith(new) for r in rolls), rolls)


def hang(engine):
    """A share that stops answering: nothing may wait on it for long, and what needs no file keeps working."""
    src, mnt = os.path.join(work, "src"), os.path.join(work, "mnt")
    make(src, ["h1.jpg", "h2.jpg"])
    os.makedirs(mnt)
    fs = subprocess.Popen(["bindfs", "-f", "--no-allow-other", src, mnt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if os.path.ismount(mnt):
                break
            time.sleep(0.05)
        if not os.path.ismount(mnt):
            print("skip the share that hangs: bindfs could not mount here")
            return
        call(engine, "import_images", folder=mnt)
        a = [i["imgid"] for i in call(engine, "list_images").json if i["path"].startswith(mnt)][0]
        call(engine, "thumbnail", imgid=a, size=200)
        call(engine, "preview", imgid=a, size=400)
        fs.send_signal(signal.SIGSTOP)
        start = time.time()
        for tool, args in [("list_images", {}), ("set_rating", {"imgids": [a], "rating": 2}),
                           ("thumbnail", {"imgid": a, "size": 200}), ("folder_status", {}), ("check_library", {}),
                           ("preview", {"imgid": a, "size": 400}),
                           ("commit_edit", {"imgid": a, "stack": [{"operation": "exposure", "params": {"exposure": 0.5}}]})]:
            res = call(engine, tool, **args)
            check("hung: %s answers" % tool, res.is_error == (tool == "preview"), res.text)
        check("hung: all of it in a few seconds", time.time() - start < 8, time.time() - start)
        fs.send_signal(signal.SIGCONT)
        time.sleep(0.5)
        call(engine, "folder_status")
        check("hung: the kept edit was applied", abs((exposure(engine, a) or 0) - 0.5) < 1e-4, exposure(engine, a))
    finally:
        fs.send_signal(signal.SIGCONT)
        subprocess.run(["fusermount3", "-uz", mnt], stderr=subprocess.DEVNULL)
        fs.wait(timeout=10)


engine = Engine(os.path.join(work, "cfg"))
try:
    away(engine)
    if shutil.which("bindfs") and shutil.which("fusermount3"):
        hang(engine)
    else:
        print("skip the share that hangs: bindfs is not installed")
finally:
    engine.close()
    shutil.rmtree(work, ignore_errors=True)
print("%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)

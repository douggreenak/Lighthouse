"""Cross-platform project check (stdlib only, Python 3.8+).

  xplat.py make ENGINE PHOTOS PROJECT RENDERS     make a project in PROJECT with edits, ratings, labels and tags, render it
  xplat.py open ENGINE PHOTOS PROJECT RENDERS     open a project (made anywhere), point it at PHOTOS, render it again
Both write RENDERS/<photo>.png, RENDERS/<photo>.history.json and RENDERS/summary.json."""
import base64, hashlib, json, os, subprocess, sys, threading, time


class Eng:
    def __init__(self, engine, cfg):
        os.makedirs(cfg, exist_ok=True)
        self.p = subprocess.Popen([engine, "--core", "--configdir", cfg, "--cachedir", os.path.join(cfg, "cache"),
                                   "--disable-opencl"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL)
        self.n = 0
        self.raw("initialize", {"capabilities": {}})

    def raw(self, method, params):
        self.n += 1
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n").encode())
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise EOFError("engine closed")
            d = json.loads(line)
            if d.get("id") == self.n:
                return d

    def call(self, tool, **args):
        d = self.raw("tools/call", {"name": tool, "arguments": args})
        if "error" in d:
            raise RuntimeError("%s: %s" % (tool, d["error"]))
        r = d["result"]
        text = "".join(c.get("text", "") for c in r["content"] if c.get("type") == "text")
        image = next((base64.b64decode(c["data"]) for c in r["content"] if c.get("type") == "image"), None)
        if r.get("isError"):
            raise RuntimeError("%s: %s" % (tool, text))
        try:
            val = json.loads(text) if text else None
        except ValueError:
            val = text
        return val, image

    def close(self):
        self.p.stdin.close()
        return self.p.wait(timeout=180)


def listing(folder):
    out = {}
    for root, _d, files in os.walk(folder):
        for f in files:
            full = os.path.join(root, f)
            out[os.path.relpath(full, folder)] = os.path.getsize(full)
    return out


def dump(e, renders, ids):
    os.makedirs(renders, exist_ok=True)
    summary = {}
    for name, imgid in sorted(ids.items()):
        hist, _ = e.call("get_history", imgid=imgid)
        _png = None
        _v, png = e.call("render", input={"imgid": imgid}, width=900, height=900)
        with open(os.path.join(renders, name + ".png"), "wb") as f:
            f.write(png)
        with open(os.path.join(renders, name + ".history.json"), "w") as f:
            json.dump(hist, f, indent=1, sort_keys=True)
        meta, _ = e.call("get_metadata", imgid=imgid)
        summary[name] = {"png_sha": hashlib.sha256(png).hexdigest()[:16], "history_ops": [h["operation"] for h in hist],
                         "rating": (meta or {}).get("rating"), "label": (meta or {}).get("color_labels", (meta or {}).get("labels")),
                         "tags": (meta or {}).get("tags")}
    return summary


def main():
    mode, engine, photos, project, renders = sys.argv[1:6]
    cfg = os.path.join(project, "lib")
    here = os.path.dirname(os.path.abspath(__file__))
    before = listing(photos)
    t0 = time.time()
    e = Eng(engine, cfg)
    if mode == "make":
        edits = json.load(open(os.path.join(here, "edits.json")))
        recipe = {"Autumn_beech": "basic", "Canon_R5": "raw", "Glacier_aerial": "heavy", "Grand_Canyon_sunset": "local",
                  "Peak_aerial": "curve", "Sand_dunes_dawn": "crop", "Snowy_ridge": "mixed"}
        e.call("import_images", folder=photos)
    else:
        rolls, _ = e.call("list_film_rolls")
        for r in rolls:
            folder = r.get("folder") or r.get("path")
            if not folder or not os.path.isdir(folder):
                got, _ = e.call("relink_film_roll", film_roll=r.get("id", r.get("film_roll")), folder=photos)
                print("relinked roll", r, "->", photos, got)
    imgs, _ = e.call("list_images")
    ids = {}
    for im in imgs:
        nm = os.path.splitext(os.path.basename(im.get("filename") or im.get("path")))[0]
        ids[nm] = im["imgid"]
    if mode == "make":
        for i, (nm, imgid) in enumerate(sorted(ids.items())):
            e.call("render", input={"imgid": imgid}, width=64, height=64, stack=edits[recipe[nm]])
            e.call("set_rating", imgids=[imgid], rating=(i % 5) + 1)
            e.call("set_color_label", imgids=[imgid], color=["red", "yellow", "green", "blue", "purple"][i % 5])
            e.call("tag_images", imgids=[imgid], tags=["xplat", "scene-%d" % i])
    summary = dump(e, renders, ids)
    rc = e.close()
    import sqlite3
    db = sqlite3.connect(os.path.join(cfg, "library.db"))
    names = {r[0]: r[1] for r in db.execute("select id, filename from images")}
    for imgid, flags in db.execute("select id, flags from images"):
        nm = os.path.splitext(names[imgid])[0]
        labels = [r[0] for r in db.execute("select color from color_labels where imgid=?", (imgid,))]
        tags = sorted(r[0] for r in db.execute("select name from data.tags t join tagged_images ti on ti.tagid=t.id where ti.imgid=?", (imgid,))) if False else []
        summary[nm].update({"rating": flags & 7, "labels": sorted(labels)})
    db.close()
    after = listing(photos)
    summary_all = {"mode": mode, "platform": sys.platform, "seconds": round(time.time() - t0, 1), "engine_exit": rc,
                   "photos_dir_changed": sorted(set(after.items()) ^ set(before.items())), "images": summary}
    with open(os.path.join(renders, "summary.json"), "w") as f:
        json.dump(summary_all, f, indent=1, sort_keys=True, default=str)
    print(json.dumps({k: v for k, v in summary_all.items() if k != "images"}, default=str), len(summary), "images")


main()

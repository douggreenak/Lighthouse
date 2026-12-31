"""AI Denoise through the engine: what it says when it cannot, and, when the model is on this computer and DENOISE_RAW names
a raw photo, that stopping leaves nothing behind and a finished copy has the edits and is stacked with the original."""
import os, shutil, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

work = tempfile.mkdtemp(prefix="lh_denoise_")
engine = Engine(os.path.join(work, "cfg"), sys.argv[1] if len(sys.argv) > 1 else None)
raw = os.environ.get("DENOISE_RAW")


def call(tool, **args):
    return engine.call(tool, **args).result(300)


def made():
    folder = os.path.join(work, "cfg", "merged")
    return os.listdir(folder) if os.path.isdir(folder) else []


try:
    models = call("list_ai_models")
    if models.is_error:
        r = call("denoise_photo", imgid=1)
        assert r.is_error and "AI" in r.text, r.text
        print("denoise: this engine has no AI, and says so")
    else:
        assert call("denoise_photo", action="status").json == {"state": "idle"}
        if raw and any(m["id"] == "rawdenoise-nind" and m["status"] == "downloaded" for m in models.json):
            os.mkdir(os.path.join(work, "photos"))
            shutil.copy(raw, os.path.join(work, "photos"))
            call("import_images", folder=os.path.join(work, "photos"))
            call("render", input={"imgid": 1}, width=200, height=200,
                 stack=[{"operation": "exposure", "enabled": True, "params": {"exposure": 0.75}}])
            call("set_rating", imgids=[1], rating=4)
            call("set_color_label", imgids=[1], color="red")
            assert call("denoise_photo", imgid=1).json["state"] == "running"
            assert call("denoise_photo", imgid=1).is_error, "one at a time"
            now = call("denoise_photo", action="stop").json
            while now["state"] == "running":
                time.sleep(0.2)
                now = call("denoise_photo", action="status").json
            assert now == {"state": "stopped"} and made() == [], (now, made())
            now = call("denoise_photo", imgid=1).json
            seen = 0.0
            while now["state"] == "running":
                assert now["progress"] >= seen
                seen = now["progress"]
                time.sleep(0.5)
                now = call("denoise_photo", action="status").json
            assert now["state"] == "done" and now["source"] == 1, now
            steps = {h["operation"]: h for h in call("get_history", imgid=now["imgid"]).json}
            assert abs(steps["exposure"]["fields"]["exposure"] - 0.75) < 1e-6
            both = {p["imgid"]: p for p in call("list_images").json}
            new, old = both[now["imgid"]], both[1]
            assert new["rating"] == 4 and new.get("color_labels") == old.get("color_labels") and old["color_labels"], (new, old)
            # quitting in the middle leaves no half-written file
            before = made()
            call("denoise_photo", imgid=1)
            engine.close()
            assert made() == before, made()
        else:
            print("denoise model part skipped: no downloaded model, or no DENOISE_RAW")
        print("denoise engine ok")
finally:
    engine.close()
    shutil.rmtree(work, ignore_errors=True)

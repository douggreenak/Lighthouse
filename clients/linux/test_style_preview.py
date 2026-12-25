"""A preview with a style looks as the photo does once the style is applied, and changes nothing.
Usage: test_style_preview.py ENGINE IMAGE"""
import os, shutil, sys, tempfile, time
import tmpclean  # noqa: F401
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import neutral_values, stack_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp()
shutil.copy(sys.argv[2], tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])


def call(tool, **args):
    r = eng.call(tool, **args).result(120)
    assert not r.is_error, (tool, r.text)
    return r


call("import_images", folder=tmp)
listed = call("list_images").json
imgid = (listed["images"] if isinstance(listed, dict) else listed)[0]["imgid"]
values = dict(neutral_values(), **{"exposure.exposure": 0.7})
call("render", input={"imgid": imgid}, width=64, height=64, stack=stack_for(values, set()))
edits = call("get_history", imgid=imgid).text
plain = call("preview", imgid=imgid, size=600).image_bytes
names = [s["name"] for s in call("list_styles", limit=2000).json["styles"]]
picked = [n for n in names if "sepia" in n or "faded" in n][:2]
assert len(picked) == 2, names[:20]
looks = {}
for name in picked:
    t = time.monotonic()
    looks[name] = call("preview", imgid=imgid, size=600, style=name).image_bytes
    print("%s: %.0f ms" % (name, (time.monotonic() - t) * 1000), end="  ")
    assert looks[name] != plain, name
assert looks[picked[0]] != looks[picked[1]], "the first does not stay under the second"
assert call("get_history", imgid=imgid).text == edits, "the photo keeps its edits"
assert call("preview", imgid=imgid, size=600).image_bytes == plain, "and its look"
assert eng.call("preview", imgid=imgid, size=600, style="no such").result(60).is_error
call("apply_style", name=picked[0], imgids=[imgid])
assert call("preview", imgid=imgid, size=600).image_bytes == looks[picked[0]], "as it looks once applied"
eng.close()
print("style preview ok")

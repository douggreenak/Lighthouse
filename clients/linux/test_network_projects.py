#!/usr/bin/env python3
"""A project on a network share keeps its catalog on the local disk and is copied back to the share (no display)."""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["LIGHTHOUSE_DATA_DIR"] = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
from lighthouse_gtk import projects as P  # noqa: E402

share = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))

# the detector: a plain folder is local, a gvfs or UNC path is not
os.environ.pop("LIGHTHOUSE_FORCE_NETWORK", None)
assert not P.is_network_path(share)
assert P.is_network_path("/run/user/1000/gvfs/smb-share:server=nas,share=photos/x.lighthouse")
assert P.is_network_path("\\\\nas\\photos\\x.lighthouse")
p = P.create(os.path.join(share, "Local"))
assert p.remote is None and p.configdir.startswith(share), "a local project works where it is"
assert P.prepare(p) is None and P.push(p) is False

os.environ["LIGHTHOUSE_FORCE_NETWORK"] = "1"
net = P.create(os.path.join(share, "Wedding"))
assert net.remote == os.path.join(share, "Wedding.library"), net.remote
assert net.configdir.startswith(os.environ["LIGHTHOUSE_DATA_DIR"]) and not net.configdir.startswith(share)
assert P.load(net.path).configdir == net.configdir and P.load(net.path).remote == net.remote


def write(folder, name, text, age=0):
    os.makedirs(folder, exist_ok=True)
    f = os.path.join(folder, name)
    with open(f, "w") as fh:
        fh.write(text)
    t = time.time() - age
    os.utime(f, (t, t))


def read(folder, name):
    with open(os.path.join(folder, name)) as f:
        return f.read()


assert P.prepare(net) is None, "a new project has nothing to pull"
write(net.configdir, "library.db", "catalog v1", 100)
os.makedirs(net.configdir + "/cache")
write(net.configdir + "/cache", "thumb", "big")
write(net.configdir, "library.db.lock", "pid")
assert P.push(net)
assert read(net.remote, "library.db") == "catalog v1"
assert not os.path.exists(net.remote + "/cache") and not os.path.exists(net.remote + "/library.db.lock"), \
    "caches and locks stay on this computer"
assert not [n for n in os.listdir(net.remote) if n.endswith(".tmp-lh")]

# the share unchanged: this computer's copy is kept as it is
write(net.configdir, "library.db", "catalog v2 (edited here)", 50)
assert P.prepare(net) is None and read(net.configdir, "library.db") == "catalog v2 (edited here)"
assert P.push(net)

# a new computer: it pulls the share's catalog
os.environ["LIGHTHOUSE_DATA_DIR"] = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
other = P.load(net.path)
assert P.prepare(other) is None and read(other.configdir, "library.db") == "catalog v2 (edited here)"
write(other.configdir, "library.db", "catalog v3 (other computer)", 20)
assert P.push(other)

# the first computer, edited nothing since it last synced: it takes the share's change
os.environ["LIGHTHOUSE_DATA_DIR"] = os.path.dirname(os.path.dirname(net.configdir))
assert not P.push(net), "closing does not write over what was changed on the share"
assert read(net.remote, "library.db") == "catalog v3 (other computer)"
os.environ["LIGHTHOUSE_DATA_DIR"] = os.path.dirname(os.path.dirname(other.configdir))
write(other.configdir, "library.db", "catalog v4 (other computer again)", 10)
P.push(other)
os.environ["LIGHTHOUSE_DATA_DIR"] = os.path.dirname(os.path.dirname(net.configdir))
assert P.prepare(net) is None and read(net.configdir, "library.db") == "catalog v4 (other computer again)", \
    read(net.configdir, "library.db")

# both sides edited: the share's wins and this computer's is kept beside it, said out loud
write(net.configdir, "library.db", "catalog mine", 5)
os.environ["LIGHTHOUSE_DATA_DIR"] = os.path.dirname(os.path.dirname(other.configdir))
write(other.configdir, "library.db", "catalog theirs", 2)
P.push(other)
os.environ["LIGHTHOUSE_DATA_DIR"] = os.path.dirname(os.path.dirname(net.configdir))
note = P.prepare(net)
assert note and "kept" in note, note
assert read(net.configdir, "library.db") == "catalog theirs"
kept = [n for n in os.listdir(os.path.dirname(net.configdir)) if ".conflict-" in n]
assert kept and read(os.path.join(os.path.dirname(net.configdir), kept[0]), "library.db") == "catalog mine"

# what the engine keeps beside the catalog goes both ways, deletions too (issue 329)
P.push(net)
write(net.configdir + "/merged", "hdr.tif", "merged picture", 40)
write(net.configdir + "/saved-versions/IMG_1", "warm.xmp", "a version", 40)
write(net.configdir + "/lighthouse-mattes", "sky.png", "a matte", 40)
write(net.configdir, "library.db", "catalog v5", 4)
assert P.push(net)
assert read(net.remote + "/saved-versions/IMG_1", "warm.xmp") == "a version"
os.environ["LIGHTHOUSE_DATA_DIR"] = os.path.dirname(os.path.dirname(other.configdir))
assert P.prepare(other) is None
assert read(other.configdir + "/merged", "hdr.tif") == "merged picture"
assert read(other.configdir + "/lighthouse-mattes", "sky.png") == "a matte"
os.remove(other.configdir + "/merged/hdr.tif")
write(other.configdir, "library.db", "catalog v6", 3)
assert P.push(other) and not os.path.exists(other.remote + "/merged/hdr.tif")
os.environ["LIGHTHOUSE_DATA_DIR"] = os.path.dirname(os.path.dirname(net.configdir))
write(net.configdir + "/merged", "never-synced.tif", "only here")
assert P.prepare(net) is None and not os.path.exists(net.configdir + "/merged/hdr.tif")
assert read(net.configdir + "/merged", "never-synced.tif") == "only here"

# a write-back cut off part way is ours, not someone else's change: the whole copy here is kept (issue 330)
write(net.configdir, "data.db", "data v1", 30)
write(net.configdir, "library.db", "catalog v7", 30)
assert P.push(net)
write(net.configdir, "data.db", "data v2 longer", 2)
write(net.configdir, "library.db", "catalog v8 with the ratings", 2)
shutil.copy2(net.configdir + "/data.db", net.remote + "/data.db")      # one of the two arrived
assert P.prepare(net) is None and read(net.configdir, "library.db") == "catalog v8 with the ratings"
assert P.push(net) and read(net.remote, "library.db") == "catalog v8 with the ratings"

# a share that is away: pushing says no and keeps the local copy
net.remote = "/proc/not-writable/x.library"
assert P.push(net) is False and read(net.configdir, "library.db") == "catalog v8 with the ratings"

# the share is disconnected: the project still opens, from the copy on this computer, and says so
os.rename(share, share + ".unplugged")
os.makedirs(share)                       # an unmounted share leaves its mount folder, empty
away = P.load(net.path)
assert away.configdir == net.configdir and away.name == "Wedding"
note = P.prepare(away)
assert note and "cannot be reached" in note, note
os.makedirs(away.remote)
assert P.push(away) is False and not os.listdir(away.remote), "nothing is written into the empty mount folder"
recents = P.Recents(os.path.join(os.environ["LIGHTHOUSE_DATA_DIR"], "r.json"))
recents.add(away)
os.environ.pop("LIGHTHOUSE_FORCE_NETWORK")
assert [i["path"] for i in recents.items()] == [net.path], "a disconnected project stays on the recent list"
print("network projects ok")

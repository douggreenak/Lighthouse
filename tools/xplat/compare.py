import json, os, subprocess, sys, numpy as np
def load(p):
    w, h = map(int, subprocess.check_output(["identify", "-format", "%w %h", p]).split())
    a = np.frombuffer(subprocess.check_output(["convert", p, "-depth", "8", "rgb:-"]), dtype=np.uint8)
    return a.reshape(h, w, 3).astype(np.int16)
def cmp(a, b):
    if a.shape != b.shape: return "SIZE %s vs %s" % (a.shape[:2], b.shape[:2])
    d = np.abs(a - b)
    return "max %3d  mean %.3f  >2: %.3f%%  >8: %.3f%%" % (d.max(), d.mean(), 100 * (d > 2).any(axis=2).mean(), 100 * (d > 8).any(axis=2).mean())
dirs = sys.argv[1:]
names = sorted(f[:-4] for f in os.listdir(dirs[0]) if f.endswith(".png"))
for n in names:
    ref = load(os.path.join(dirs[0], n + ".png"))
    for d in dirs[1:]:
        print("%-22s %-34s vs %-34s %s" % (n, os.path.basename(d.rstrip("/")), os.path.basename(dirs[0].rstrip("/")), cmp(ref, load(os.path.join(d, n + ".png")))))

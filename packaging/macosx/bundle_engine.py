#!/usr/bin/env python3
"""Copy the headless engine and every non-system library it needs into a Lighthouse.app bundle.

usage: bundle_engine.py INSTALL_DIR APP_DIR

INSTALL_DIR is a `ninja install` tree (bin/lighthouse-engine, lib/darktable, share/darktable) built without the
GTK window. The bundle gets the layout darktable expects inside an app: executables in Contents/MacOS, libraries in
Contents/Resources/lib, plugins in Contents/Resources/lib/darktable, data in Contents/Resources/share/darktable.
Every library is copied once, its install name and its dependencies are rewritten to @executable_path/../Resources/lib,
and the rpaths that pointed into Homebrew or the build folder are removed, so the app runs on a Mac with nothing installed.
"""
import os, re, shutil, subprocess, sys

inst, app = sys.argv[1], sys.argv[2]
macos = os.path.join(app, "Contents/MacOS")
res = os.path.join(app, "Contents/Resources")
libdir = os.path.join(res, "lib")
dtlib = os.path.join(libdir, "darktable")
for d in (macos, libdir, dtlib):
    os.makedirs(d, exist_ok=True)

def run(*a):
    return subprocess.run(a, check=True, capture_output=True, text=True).stdout

def deps(path):
    out = run("otool", "-L", path).splitlines()[1:]
    return [l.strip().split(" (")[0] for l in out if l.strip()]

def rpaths(path):
    out = run("otool", "-l", path).splitlines()
    r = []
    for i, l in enumerate(out):
        if "cmd LC_RPATH" in l:
            m = re.search(r"path (.+) \(offset", out[i + 2])
            if m: r.append(m.group(1))
    return r

system = ("/usr/lib/", "/System/")
search = ["/usr/local/lib"] + [os.path.join("/usr/local/opt", d, "lib") for d in sorted(os.listdir("/usr/local/opt"))] \
    if os.path.isdir("/usr/local/opt") else []
inst_lib = os.path.join(inst, "lib/darktable")
# extra library folders (a local OpenCV build, for instance), separated by colons
search += [d for d in os.environ.get("LIGHTHOUSE_EXTRA_LIBS", "").split(":") if d]

def resolve(dep, owner, owner_rpaths):
    if dep.startswith(system): return None
    if dep.startswith("@loader_path/"): return os.path.realpath(os.path.join(os.path.dirname(owner), dep[13:]))
    if dep.startswith("@executable_path/"): return None
    if dep.startswith("@rpath/"):
        name = dep[7:]
        for d in [inst_lib] + owner_rpaths + search:
            p = os.path.join(d, name)
            if os.path.exists(p): return os.path.realpath(p)
        raise SystemExit(f"cannot find {dep} needed by {owner}")
    if os.path.exists(dep): return os.path.realpath(dep)
    base = os.path.basename(dep)
    for d in search:
        p = os.path.join(d, base)
        if os.path.exists(p): return os.path.realpath(p)
    raise SystemExit(f"cannot find {dep} needed by {owner}")

done = {}      # real source path -> bundled path
todo = []

def add(src, dest):
    if src in done: return done[src]
    shutil.copy2(src, dest); os.chmod(dest, 0o755)
    done[src] = dest; todo.append((src, dest))
    return dest

# the roots
engine_dest = os.path.join(macos, "lighthouse-engine")
add(os.path.realpath(os.path.join(inst, "bin/lighthouse-engine")), engine_dest)
# HDR merge and panorama stitching, when the build had OpenCV's photo and stitching modules
merge_src = os.path.join(inst, "bin/lighthouse-merge")
if os.path.exists(merge_src):
    add(os.path.realpath(merge_src), os.path.join(macos, "lighthouse-merge"))
for root, _, files in os.walk(inst_lib):
    for f in files:
        if f.endswith((".so", ".dylib")):
            rel = os.path.relpath(os.path.join(root, f), inst_lib)
            dest = os.path.join(dtlib, rel); os.makedirs(os.path.dirname(dest), exist_ok=True)
            add(os.path.realpath(os.path.join(root, f)), dest)
shutil.copytree(os.path.join(inst, "share"), os.path.join(res, "share"), dirs_exist_ok=True, symlinks=False)

i = 0
while i < len(todo):
    src, dest = todo[i]; i += 1
    rp = rpaths(src)
    changes = []
    for dep in deps(src):
        if dep.startswith(system): continue
        real = resolve(dep, src, rp)
        if real is None: continue
        if os.path.basename(real) == "libdarktable.dylib":
            target = os.path.join(dtlib, "libdarktable.dylib")
            if real not in done: add(real, target)
        elif real in done:
            target = done[real]
        else:
            target = add(real, os.path.join(libdir, os.path.basename(real)))
        if os.path.realpath(target) == os.path.realpath(dest): continue   # its own id
        changes.append((dep, "@executable_path/../Resources/" + os.path.relpath(target, res)))
    args = ["install_name_tool"]
    for old, new in changes: args += ["-change", old, new]
    for r in rp: args += ["-delete_rpath", r]
    if dest.endswith((".dylib", ".so")):
        args += ["-id", "@executable_path/../Resources/" + os.path.relpath(dest, res)]
    if len(args) > 1:
        subprocess.run(args + [dest], check=True, capture_output=True)

# nothing may still point at Homebrew or the build folder
bad = []
for _, dest in todo:
    for dep in deps(dest):
        if dep.startswith(("/usr/local", "/opt/homebrew", os.path.expanduser("~"))): bad.append((dest, dep))
    if rpaths(dest): bad.append((dest, "rpath " + ",".join(rpaths(dest))))
for b in bad[:20]: print("LEAK", *b)
for _, dest in todo:
    subprocess.run(["codesign", "--force", "-s", "-", dest], check=True, capture_output=True)
print(f"bundled {len(todo)} files, {sum(os.path.getsize(d) for _, d in todo) // 1000000} MB")
sys.exit(1 if bad else 0)

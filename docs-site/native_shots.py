#!/usr/bin/env python3
"""Turn raw pictures of the Mac and Windows apps into the ones the documentation shows: cut to the part that matters,
the control in question framed in orange.

usage: native_shots.py RAW_DIR mac|windows light|dark OUT_DIR

The raw pictures come from the apps' own test drivers (clients/macos/.../Drive.swift, `shot`, and
clients/windows/.../MainWindow.Drive.cs, NAME.snap), with the window at 1240x690 on the Mac and 1300x860 on Windows.
On Windows, menus and dialogs are pictures of their own, NAME-popN.png, with their places in NAME.places.
"""
import os
import subprocess
import sys

RAW, SYSTEM, THEME, OUT = sys.argv[1:5]
MARK = "#ff8c1a"


def bar(x, y=26, half=19):
    return (x - half, y - 18, x + half, y + 18)


# the tools under the histogram, by their place in the row
def tool(i, x=956, y=189, step=49.6, half=24):
    return (x + i * step - half, y - 22, x + i * step + half, y + 22)


# name: (the part to keep, None for all of it; frames)
MAC = {
    "library_grid": (None, []), "library_filter": ((170, 0, 1240, 460), [(243, 52, 896, 87)]),
    "import_menu": ((400, 0, 1240, 420), [(632, 5, 752, 47)]), "photo_menu": ((170, 0, 1100, 690), []),
    "import_options": ((330, 80, 910, 600), []), "export": ((370, 80, 870, 620), []), "info": ((370, 160, 870, 530), []),
    "merge_hdr": ((330, 40, 910, 670), []), "merge_pano": ((330, 80, 910, 640), []), "side_by_side": (None, []), "welcome": (None, []),
    "editor": (None, []), "editor_tools": ((600, 0, 1240, 310), [(930, 166, 1230, 212)]), "slider_reset": ((920, 52, 1240, 690), []),
    "presets": ((640, 0, 1240, 520), [bar(1180, 281, 48)]), "history": ((400, 0, 1060, 340), [bar(706)]),
    "compare": (None, [bar(836, half=38)]), "clipping": (None, [(936, 62, 1228, 160)]), "curve": (None, [tool(3)]), "spots": (None, [tool(1)]),
    "color_mixer": (None, [tool(4)]), "color_grading": (None, [tool(5)]), "crop": (None, [tool(0)]), "straighten": (None, []),
    "masks_panel": (None, [tool(2)]), "mask_gradient": (None, []), "mask_radial": (None, []), "mask_brush": (None, []),
    "mask_luminance": (None, []), "mask_combine": (None, []), "mask_combine_menu": ((640, 100, 1240, 690), []),
}
WINDOWS = {
    "library_grid": (None, []), "library_filter": ((620, 0, 1284, 640), [(958, 44, 1030, 77)]),
    "import_menu": ((620, 0, 1284, 400), [(872, 44, 954, 77)]), "photo_menu": ((620, 0, 1284, 839), []),
    "import_options": ("dialog", []), "export": ("dialog", []), "info": ("dialog", []), "merge_hdr": ("dialog", []), "merge_pano": ("dialog", []),
    "side_by_side": (None, []), "welcome": (None, []), "editor": (None, []), "editor_tools": ((640, 28, 1284, 350), []),
    "slider_reset": ((950, 190, 1284, 660), []), "presets": ((560, 28, 1284, 700), []), "history": ((0, 28, 800, 480), []),
    "compare": (None, []), "clipping": (None, []), "curve": (None, []), "spots": (None, []), "color_mixer": (None, []), "color_grading": (None, []),
    "crop": (None, []), "straighten": (None, []), "masks_panel": (None, []), "mask_gradient": (None, []), "mask_radial": (None, []),
    "mask_brush": (None, []), "mask_luminance": (None, []), "mask_combine": (None, []), "mask_combine_menu": ((640, 330, 1284, 839), []),
    "subject_click": (None, []), "subject_done": (None, []),
}
# the buttons of the Windows editor, from the left and top of the window
WIN_TOOLS = {"history": bar(181, 62, 22), "presets": bar(1215, 311, 52), "compare": bar(312, 62, 42), "clipping": (956, 94, 1268, 194)}
WIN_TOOLS.update({name: tool(i, 983, 228, 51.8, 26) for i, name in enumerate(("crop", "spots", "masks_panel", "curve", "color_mixer", "color_grading"))})
WIN_TOOLS["editor_tools"] = (954, 202, 1272, 254)


def run(*args):
    return subprocess.run([str(a) for a in args], check=True, capture_output=True, text=True).stdout


def whole_window(name, tmp):
    """The Windows window with what floats over it, as it is on the screen."""
    src = "%s/%s" % (RAW, "editor" if name == "editor_tools" else name)
    page = "#f3f3f3" if THEME == "light" else "#202020"
    # a mask's line past the edge makes the picture wider than the window, which ends at the bottom right of what was drawn
    w, h, x, y = (int(v) for v in run("identify", "-format", "%w %h %X %Y", src + ".png[0]").split()[:4])
    if w > 1284 or h > 839:
        geo = run("convert", src + ".png", "-trim", "-format", "%w %h %X %Y", "info:").split()
        gw, gh, gx, gy = (int(v) for v in geo)
        run("convert", src + ".png", "-crop", "1284x839+%d+%d" % (gx + gw - 1284, gy + gh - 839), "+repage", tmp)
    else:
        run("convert", src + ".png", tmp)
    run("convert", tmp, "-background", page, "-flatten", tmp)
    dialog = None
    pops = []
    if os.path.exists(src + ".places") and name != "editor_tools":
        for line in open(src + ".places", encoding="utf-8-sig"):
            n, x, y, _h, _v, kind = line.split()[:6]
            pic = "%s-pop%s.png" % (src, n)
            if kind != "ToolTip" and os.path.exists(pic):
                pops.append((kind, int(x), int(y), pic))
    pops.sort(key=lambda p: p[0] != "Rectangle")        # the shade behind a dialog goes under it
    card = "#ffffff" if THEME == "light" else "#2c2c2c"
    for i, (kind, x, y, pic) in enumerate(reversed(pops) if name == "mask_combine_menu" else pops):
        if kind == "Rectangle":
            run("convert", tmp, "-fill", "#00000060" if THEME == "light" else "#00000090", "-draw", "rectangle 0,0 1284,839", tmp)
            continue
        if kind == "ContentDialog":
            gw, gh, gx, gy = (int(v) for v in run("convert", pic, "-channel", "A", "-threshold", "90%", "+channel", "-trim", "-format", "%w %h %X %Y", "info:").split())
            dialog = (gx - 24, gy - 24, gx + gw + 24, gy + gh + 24)
        else:
            pw, ph = (int(v) for v in run("identify", "-format", "%w %h", pic).split())
            x, y = min(x, 1276 - pw), min(max(y, 8), max(8, 831 - ph))       # a menu may reach past the window
            pad = 0 if kind == "MenuFlyoutPresenter" else 16
            run("convert", tmp, "-fill", card, "-stroke", "#00000030" if THEME == "light" else "#ffffff20", "-draw",
                "roundrectangle %d,%d %d,%d 8,8" % (x - pad, y - pad, x + pw + pad, y + ph + pad), tmp)
        run("convert", tmp, pic, "-geometry", "+%d+%d" % (x, y), "-composite", tmp)
    return dialog


def main():
    os.makedirs("%s/%s" % (OUT, SYSTEM), exist_ok=True)
    tmp = "%s/_%s_%s.png" % (OUT, SYSTEM, THEME)
    for name, (part, marks) in (MAC if SYSTEM == "mac" else WINDOWS).items():
        raw = "%s/%s.png" % (RAW, "editor" if name == "editor_tools" else name)
        if not os.path.exists(raw):
            print("missing", raw)
            continue
        if SYSTEM == "windows":
            dialog = whole_window(name, tmp)
            if part == "dialog":
                part = dialog
            marks = marks + ([WIN_TOOLS[name]] if name in WIN_TOOLS else [])
        else:
            run("convert", raw, tmp)
        args = ["convert", tmp]
        for m in marks:
            args += ["-fill", "none", "-stroke", MARK, "-strokewidth", "3", "-draw", "roundrectangle %d,%d %d,%d 9,9" % tuple(m)]
        if part:
            x0, y0, x1, y1 = part
            args += ["-crop", "%dx%d+%d+%d" % (x1 - max(x0, 0), y1 - max(y0, 0), max(x0, 0), max(y0, 0)), "+repage"]
        run(*args, "-quality", "82", "%s/%s/%s.%s.webp" % (OUT, SYSTEM, name, THEME))
    os.remove(tmp)


if __name__ == "__main__":
    main()

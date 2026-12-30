#!/usr/bin/env python3
"""Every develop slider, checked for doing what its name says, through a real engine.

usage: test_slider_audit.py ENGINE_BINARY IMAGE [--table]

test_develop_engine.py proves a slider changes the picture. This goes further, per slider:
  * neutral is a no-op: a module put in the stack with every field at neutral leaves the picture untouched, so
    touching one slider never jumps the whole picture;
  * both ends of the range are accepted and give a sound picture (not blank, not clipped to one value);
  * the effect grows as the slider moves further (a third, two thirds, all the way);
  * a signed slider changes the picture in both directions, and the two are different;
  * the direction matches the name (Exposure + is brighter, Saturation + more colourful, Temp + warmer, ...);
  * the value the slider was given reads back from the history exactly, at neutral and at both ends.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

from lighthouse_gtk.develop import (SECTIONS, EXTRA, FIXED, _OPS, neutral_values, stack_for,  # noqa: E402
                                    values_from_history)
from lighthouse_gtk.engine import Engine  # noqa: E402

# sliders that only show once another one in the module is away from neutral
DRIVER = {"sharpen.radius": "sharpen.amount",
          "nlmeans.chroma": "nlmeans.luma",
          "graduatednd.rotation": "graduatednd.density",
          "graduatednd.offset": "graduatednd.density",
          "graduatednd.hardness": "graduatednd.density",
          "vignette.scale": "vignette.brightness",
          "vignette.falloff_scale": "vignette.brightness",
          "grain.scale": "grain.strength",
          "splittoning.shadow_hue": "splittoning.shadow_saturation",
          "splittoning.highlight_hue": "splittoning.highlight_saturation",
          "splittoning.balance": "splittoning.shadow_saturation",
          "colorbalancergb.global_H": "colorbalancergb.global_C",
          "colorbalancergb.shadows_H": "colorbalancergb.shadows_C",
          "colorbalancergb.midtones_H": "colorbalancergb.midtones_C",
          "colorbalancergb.highlights_H": "colorbalancergb.highlights_C"}
ON_RAMP = {"splittoning"}
BIG = {"sharpen", "nlmeans"}          # scale with the output size and skip small previews
# crop edges that would leave no picture at all are not a state a person can reach: the ends the sliders really take
CROP_VALID = {"crop.cx": (0, 90), "crop.cy": (0, 90), "crop.cw": (10, 100), "crop.ch": (10, 100)}
# a slider whose far end is one-sided from neutral, or whose "both directions" make no sense
# sliders on a circle: the two ends are the same place, so only the middle shows an effect and the ends are not compared
WRAPS = {"colorbalancergb.global_H", "colorbalancergb.shadows_H", "colorbalancergb.midtones_H", "colorbalancergb.highlights_H",
         "colorbalancergb.hue_angle", "graduatednd.rotation", "splittoning.shadow_hue", "splittoning.highlight_hue"}
# Brilliance at -100 is no brilliance at all: black by definition, and it falls smoothly towards it
BLACK_AT_END = {"colorbalancergb.brilliance_global"}
ALL = tuple(s for sec in SECTIONS for s in sec.sliders)      # the ones on the whole photo; masks have their own audit
ONE_SIDED = {s.key for s in ALL if s.neutral in (s.lo, s.hi)}


def ramp_png(w=256, h=16):
    """A grey ramp, black to white, as a PNG: every tone once."""
    import struct
    import zlib
    raw = b"".join(b"\x00" + bytes(v for x in range(w) for v in (x, x, x)) for _ in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def decode(data):
    stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
    pb = GdkPixbuf.Pixbuf.new_from_stream(stream, None)
    return pb.get_width(), pb.get_height(), pb.get_n_channels(), pb.get_rowstride(), bytes(pb.get_pixels())


class Pic:
    """Statistics of one preview, on a 0..255 scale."""

    def __init__(self, data):
        self.w, self.h, n, stride, px = decode(data)
        self.raw = data
        lum, sat, warm, grad = [], [], [], []
        rows = []
        for y in range(self.h):
            row = []
            for x in range(self.w):
                i = y * stride + x * n
                r, g, b = px[i], px[i + 1], px[i + 2]
                row.append((0.2126 * r + 0.7152 * g + 0.0722 * b, r, g, b))
            rows.append(row)
        for y, row in enumerate(rows):
            for x, (l, r, g, b) in enumerate(row):
                lum.append(l)
                sat.append(max(r, g, b) - min(r, g, b))
                warm.append(r - b)
                if x + 1 < self.w and y + 1 < self.h:
                    grad.append(abs(l - row[x + 1][0]) + abs(l - rows[y + 1][x][0]))
        srt = sorted(lum)
        n_ = len(srt)
        self.pixels = [(row[x][1], row[x][2], row[x][3]) for row in rows for x in range(self.w)]
        self.mean = sum(lum) / n_
        self.std = (sum((v - self.mean) ** 2 for v in lum) / n_) ** 0.5
        self.sat = sum(sat) / n_
        self.warm = sum(warm) / n_
        self.edge = sum(grad) / max(len(grad), 1)
        self.low = sum(srt[: n_ // 10]) / max(n_ // 10, 1)          # the darkest tenth
        self.high = sum(srt[-(n_ // 10):]) / max(n_ // 10, 1)       # the brightest tenth
        self.distinct = len(set(v // 4 for v in lum))

    def dist(self, other):
        if (self.w, self.h) != (other.w, other.h):
            return 255.0                                         # a different size is as different as it gets
        total = 0
        for a, b in zip(self.pixels, other.pixels):
            total += abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])
        return total / (3 * len(self.pixels))


# (metric, sign): moving the slider up must raise (+1) or lower (-1) this
EXPECT = {
    "exposure.exposure": ("mean", 1),
    "colorbalancergb.contrast": ("std", 1),
    "shadhi.highlights": ("high", 1),
    "shadhi.shadows": ("low", 1),
    "toneequal.whites": ("high", 1),
    "exposure.black": ("low", 1),
    "contrastntexture.gain_fine": ("edge", 1),
    "contrastntexture.gain_coarse": ("std", 1),
    "colorbalancergb.vibrance": ("sat", 1),
    "colorbalancergb.saturation_global": ("sat", 1),
    "channelmixerrgb.temperature": ("warm", 1),
    "colorbalancergb.chroma_global": ("sat", 1),
    "colorbalancergb.brilliance_global": ("mean", 1),
    "colorbalancergb.shadows_Y": ("low", 1),
    "sharpen.amount": ("edge", 1),
    "grain.strength": ("edge", 1),
    "nlmeans.luma": ("edge", -1),
    "soften.amount": ("mean", 1),
}


def main(binary, image, table=False):
    problems = []
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "p")
        os.makedirs(photos)
        shutil.copy(image, os.path.join(photos, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=photos).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            cache = {}
            ramp = ramp_png()
            rdir = os.path.join(tmp, "r")
            os.makedirs(rdir)
            open(os.path.join(rdir, "ramp.png"), "wb").write(ramp)
            eng.call("import_images", folder=rdir).result(120)
            rid = [i["imgid"] for i in eng.call("list_images").result(30).json if i["imgid"] != imgid][0]


            def pic(stack, size, on=None):
                on = on or imgid
                key = (repr(stack), size, on)
                if key not in cache:
                    r = eng.call("preview", imgid=on, size=size, stack=stack).result(120)
                    assert not r.is_error, "the engine refused %s: %s" % (stack, r.text)
                    cache[key] = Pic(r.image_bytes)
                return cache[key]

            by_key = {s.key: s for s in ALL}

            def values_with(s, v):
                vals = neutral_values()
                if s.key in DRIVER:
                    d = by_key[DRIVER[s.key]]
                    vals[d.key] = d.neutral + (d.hi - d.neutral if abs(d.hi - d.neutral) >= abs(d.neutral - d.lo) else d.lo - d.neutral) * 0.66
                vals[s.key] = v
                return vals

            def base_of(s):
                vals = values_with(s, s.neutral)
                return vals

            # 1. neutral is a no-op, module by module
            plain = pic([], 256)
            for op in _OPS:
                params = dict(FIXED.get(op, {}), **EXTRA.get(op, {}))
                for s in ALL:
                    if s.op == op:
                        params[s.field] = s.neutral * s.factor + s.offset
                moved = pic([{"operation": op, "params": params}], 256 if op not in BIG else 1600)
                same = pic([], 256 if op not in BIG else 1600)
                d = moved.dist(same)
                if d > 0.75:
                    problems.append("%s: switched on with every slider at neutral it already changes the picture (%.2f)" % (op, d))

            # 2-6. each slider on its own
            for s in ALL:
                size = 1600 if s.op in BIG else 256
                on = rid if s.op in ON_RAMP else imgid          # a photo with few bright pixels cannot show highlight toning
                base_vals = base_of(s)
                base = pic(stack_for(base_vals), size, on)
                reach = {}
                clo, chi = CROP_VALID.get(s.key, (s.lo, s.hi))
                if s.key in WRAPS:                  # the middle of a circle is as far from neutral as it gets
                    mid = s.neutral + (s.hi - s.lo) / 2
                    p = pic(stack_for(values_with(s, mid)), size, on)
                    if p.dist(base) < 0.05:
                        problems.append("%s: half way round the circle shows no effect" % s.key)
                    continue
                for name, end in (("lo", clo), ("hi", chi)):
                    if end == s.neutral:
                        continue
                    steps = []
                    for t in (1 / 3, 2 / 3, 1.0):
                        v = s.neutral + (end - s.neutral) * t
                        p = pic(stack_for(values_with(s, v)), size, on)
                        steps.append((p, p.dist(base)))
                    reach[name] = steps
                    end_pic = steps[-1][0]
                    if s.key not in BLACK_AT_END and (end_pic.distinct < 8 or end_pic.mean < 2 or end_pic.mean > 253):
                        problems.append("%s at %s (%g): the picture is blank or clipped (mean %.1f, %d levels)" %
                                        (s.key, name, end, end_pic.mean, end_pic.distinct))
                    d = [x[1] for x in steps]
                    if d[2] < 0.05:
                        problems.append("%s at %s (%g): no visible effect" % (s.key, name, end))
                    elif not (d[0] <= d[1] * 1.05 + 0.02 and d[1] <= d[2] * 1.05 + 0.02):
                        problems.append("%s toward %s: the effect does not grow with the slider (%.2f %.2f %.2f)" %
                                        (s.key, name, d[0], d[1], d[2]))
                if "lo" in reach and "hi" in reach:
                    lo_p, hi_p = reach["lo"][-1][0], reach["hi"][-1][0]
                    if lo_p.dist(hi_p) < 0.05:
                        problems.append("%s: the two ends look the same" % s.key)
                    want = EXPECT.get(s.key)
                    if want:
                        m, sign = want
                        a, b = getattr(lo_p, m), getattr(hi_p, m)
                        rows.append((s.key, m, a, b))
                        if (b - a) * sign <= 0:
                            problems.append("%s: going up should %s %s, it went %.1f -> %.1f" %
                                            (s.key, "raise" if sign > 0 else "lower", m, a, b))
                elif want := EXPECT.get(s.key):
                    m, sign = want
                    end = reach.get("hi") or reach.get("lo")
                    if end:
                        up = "hi" in reach
                        v = getattr(end[-1][0], m) - getattr(base, m)
                        rows.append((s.key, m, getattr(base, m), getattr(end[-1][0], m)))
                        if v * sign * (1 if up else -1) <= 0:
                            problems.append("%s: wrong direction for %s (%.1f -> %.1f)" % (s.key, m, getattr(base, m), getattr(end[-1][0], m)))


            # tone equalizer bands, on a grey ramp: a band lifts its own tones when raised and darkens them when lowered, and
            # the bands run in order from the deepest shadows to the brightest highlights

            def ramp_row(stack):
                r = eng.call("preview", imgid=rid, size=256, stack=stack).result(120)
                assert not r.is_error, r.text
                p = Pic(r.image_bytes)
                return [sum(p.pixels[(p.h // 2) * p.w + x]) / 3 for x in range(p.w)]

            plain_row = ramp_row([])
            centres = []
            for band in ("ultra_deep_blacks", "deep_blacks", "blacks", "shadows", "midtones", "highlights", "whites"):
                up = neutral_values(); up["toneequal." + band] = 100
                dn = neutral_values(); dn["toneequal." + band] = -100
                u, d = ramp_row(stack_for(up)), ramp_row(stack_for(dn))
                du = [u[i] - plain_row[i] for i in range(len(u))]
                dd = [d[i] - plain_row[i] for i in range(len(d))]
                peak = max(range(len(du)), key=lambda i: du[i])
                if du[peak] < 5 or dd[peak] > -3:
                    problems.append("toneequal.%s: its own tones should get lighter going up (%+.1f) and darker going down (%+.1f)" %
                                    (band, du[peak], dd[peak]))
                side = max(abs(v) for i, v in enumerate(du + dd) if abs((i % len(du)) - peak) > 50)
                if side > 0.8 * max(du[peak], -dd[peak]):
                    problems.append("toneequal.%s: tones far from the band change as much as its own (%.1f vs %.1f)" % (band, side, du[peak]))
                centres.append((peak, band))
            if [c for c, _b in centres] != sorted(c for c, _b in centres):
                problems.append("tone equalizer bands out of order along the ramp: %s" % centres)

            # 6. what was set reads back exactly: at neutral, both ends and a middle value. This commits to the history,
            # so it runs after every preview above, with every module switched off first so nothing carries over
            for s in ALL:
                lo, hi = CROP_VALID.get(s.key, (s.lo, s.hi))
                for v in (s.neutral, lo, hi, (lo + hi) / 2):
                    vals = values_with(s, v)
                    r = eng.call("render", input={"imgid": imgid}, width=64, height=64,
                                 stack=stack_for(vals, active_ops=set(_OPS))).result(120)
                    if r.is_error:
                        problems.append("%s = %g: render failed: %s" % (s.key, v, r.text[:100]))
                        continue
                    got = values_from_history(eng.call("get_history", imgid=imgid).result(30).json)
                    # the value is stored as a 32-bit float; allow its rounding, not more
                    if abs(got[s.key] - v) > 1e-4 * max(1.0, abs(v)) + abs(s.factor) * 1e-6 * 100:
                        problems.append("%s = %g reads back as %g" % (s.key, v, got[s.key]))
                    for k, gv in got.items():       # no other slider may have moved
                        o = by_key[k]
                        if k != s.key and k != DRIVER.get(s.key) and abs(gv - o.neutral) > 1e-6 * (o.hi - o.lo):
                            problems.append("%s = %g also moved %s to %g" % (s.key, v, k, gv))
                            break
        finally:
            eng.close()
    if table:
        for r in rows:
            print("%-40s %-5s %7.1f -> %7.1f" % r)
    for p in problems:
        print("PROBLEM:", p)
    print("slider audit: %d sliders, %d problems" % (len(ALL), len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(main(args[0], args[1], "--table" in sys.argv))

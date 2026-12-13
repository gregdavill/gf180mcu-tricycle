"""Floorplan image for macro_placer.py --report --png (needs Pillow, which
the nix shell has).

Two panels of the die side by side, so an agent can open one image:
  left   placement: the block cells (heat map per block), the Metal5
         straps, the pads, the macros with halos and pins, a line from each
         macro to its block's cell centroid (solid) and to the centroid of
         the cells its nets reach (dotted), hard-rule failures in red, and
         the suggested moves as arrows to a dashed outline
  right  routing: the global-routing congestion (all layers, or one), the
         numbered hot spots of the text report, detailed-routing markers,
         KLayout DRC and antenna markers, and the failing setup end points
"""

import math

from PIL import Image, ImageDraw, ImageFont

import macro_placer_analysis as A

PANEL_W = 1500
MARGIN = 16
LEGEND_H = 150


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def hex_rgb(h):
    n = int(h[1:], 16)
    return (n >> 16 & 255, n >> 8 & 255, n & 255)


class View:
    def __init__(self, die, x0, y0, w, h):
        self.die = die
        self.k = min(w / (die[2] - die[0]), h / (die[3] - die[1]))
        self.x0, self.y0 = x0, y0
        self.h = (die[3] - die[1]) * self.k

    def p(self, x, y):
        return (self.x0 + (x - self.die[0]) * self.k, self.y0 + self.h - (y - self.die[1]) * self.k)

    def r(self, r):
        a, b = self.p(r[0], r[3]), self.p(r[2], r[1])
        return [a[0], a[1], b[0], b[1]]


def dashed_rect(d, box, fill, width=1, dash=5):
    x0, y0, x1, y1 = box
    for (a, b), (c, e) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        n = max(1, int(math.hypot(c - a, e - b) / dash))
        for i in range(0, n, 2):
            t0, t1 = i / n, min(1, (i + 1) / n)
            d.line([a + (c - a) * t0, b + (e - b) * t0, a + (c - a) * t1, b + (e - b) * t1], fill=fill, width=width)


def dotted_line(d, a, b, fill, width=1, dash=4):
    n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / dash))
    for i in range(0, n, 2):
        t0, t1 = i / n, min(1, (i + 1) / n)
        d.line([a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0,
                a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1], fill=fill, width=width)


def arrow(d, a, b, fill, width=2):
    d.line([a, b], fill=fill, width=width)
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    for s in (-0.5, 0.5):
        d.line([b, (b[0] - 10 * math.cos(ang + s), b[1] - 10 * math.sin(ang + s))], fill=fill, width=width)


def base(d, v, sess, fnt):
    fp, run = sess.fp, sess.run
    d.rectangle(v.r(fp["die"]), fill=(251, 251, 249, 255), outline=(200, 200, 195, 255))
    dashed_rect(d, v.r(fp["core"]), (138, 138, 132, 255))
    if run.get("pads"):
        for p in run["pads"]:
            d.rectangle(v.r([p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"]]),
                        fill=(225, 225, 222, 255), outline=(205, 205, 200, 255))


def macro_boxes(d, v, sess, ev, fnt, labels=True, pins=False):
    fp = sess.fp
    hx, hy = fp["halo"]
    by = {e["inst"]: e for e in ev}
    for m in fp["macros"]:
        r = A.rect(m)
        e = by.get(m["inst"], {})
        bad = bool(e.get("issues"))
        ink = (214, 39, 40, 255) if bad else (58, 58, 54, 255)
        if m["movable"]:
            dashed_rect(d, v.r([r[0] - hx, r[1] - hy, r[2] + hx, r[3] + hy]), ink if bad else (120, 120, 115, 255),
                        dash=3)
        d.rectangle(v.r(r), fill=(232, 230, 223, 200) if m["movable"] else (208, 208, 204, 220), outline=ink,
                    width=2 if bad else 1)
        if pins and sess.model.ok() and m["inst"] in sess.model.access:
            for pin in sess.model.access[m["inst"]]:
                x, y = sess.model.pin_xy(m, pin)
                px, py = v.p(x, y)
                d.rectangle([px - 1.5, py - 1.5, px + 1.5, py + 1.5], fill=(40, 40, 40, 255))
        if labels and m["movable"]:
            c = v.p((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
            t = f"{m['label']} {m['orient']}"
            d.text(c, t, fill=(30, 30, 28, 255), font=fnt, anchor="mm")


def panel_placement(img, v, sess, rep, fnt, small):
    d = ImageDraw.Draw(img, "RGBA")
    base(d, v, sess, fnt)
    run = sess.run
    if run.get("groups"):
        b = run["bin"]
        for g in run["groups"]:
            if not g["bins"]:
                continue
            col = hex_rgb(g["color"])
            counts = sorted(q[2] for q in g["bins"])
            ref = counts[int(len(counts) * 0.95)] or 1
            for ix, iy, n in g["bins"]:
                a = int(255 * min(0.8, 0.12 + 0.68 * n / ref))
                d.rectangle(v.r([ix * b, iy * b, (ix + 1) * b, (iy + 1) * b]), fill=col + (a,))
    for s in run.get("straps") or []:
        col = (214, 39, 40, 28) if s["net"] == "VDD" else (31, 119, 180, 28)
        a, b = v.p(s["x0"], s["y"] + s["w"] / 2), v.p(s["x1"], s["y"] - s["w"] / 2)
        d.rectangle([a[0], a[1], b[0], b[1]], fill=col)
    ev = {e["inst"]: e for e in rep["macros"]}
    macro_boxes(d, v, sess, rep["macros"], fnt, labels=False, pins=True)
    groups = {g["name"]: g for g in run.get("groups", [])}
    for m in sess.fp["macros"]:
        e = ev.get(m["inst"])
        if not e:
            continue
        r = A.rect(m)
        c = v.p((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        g = groups.get(m.get("owner"))
        if g and g.get("centroid"):
            col = hex_rgb(g["color"]) + (230,)
            q = v.p(*g["centroid"])
            d.line([c, q], fill=col, width=2)
            d.ellipse([q[0] - 5, q[1] - 5, q[0] + 5, q[1] + 5], fill=col, outline=(255, 255, 255, 255))
        if e.get("net_centroid"):
            q = v.p(*e["net_centroid"])
            dotted_line(d, c, q, (20, 20, 20, 220), 2)
            d.line([q[0] - 5, q[1] - 5, q[0] + 5, q[1] + 5], fill=(20, 20, 20, 255), width=2)
            d.line([q[0] - 5, q[1] + 5, q[0] + 5, q[1] - 5], fill=(20, 20, 20, 255), width=2)
    for s in rep.get("suggestions") or []:
        m = next(q for q in sess.fp["macros"] if q["inst"] == s["inst"])
        tgt = s.get("move") or (dict(s["orient"], orient=s["orient"]["to"]) if "orient" in s else None)
        if not tgt:
            continue
        r0 = A.rect(m)
        r1 = A.rect(m, tgt["x"], tgt["y"], tgt["orient"])
        dashed_rect(d, v.r(r1), (0, 128, 64, 255), width=2, dash=6)
        a = v.p((r0[0] + r0[2]) / 2, (r0[1] + r0[3]) / 2)
        b = v.p((r1[0] + r1[2]) / 2, (r1[1] + r1[3]) / 2)
        if math.hypot(b[0] - a[0], b[1] - a[1]) > 4:
            arrow(d, a, b, (0, 128, 64, 255))
        d.text((b[0], b[1] + 14), f"-> {tgt['orient']}", fill=(0, 110, 55, 255), font=small, anchor="mm")
    for m in sess.fp["macros"]:
        if m["movable"]:
            r = A.rect(m)
            c = v.p((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
            e = ev.get(m["inst"], {})
            d.text(c, f"{m['label']} {m['orient']}", fill=(20, 20, 18, 255), font=fnt, anchor="mm",
                   stroke_width=2, stroke_fill=(255, 255, 255, 200))
            if "wl" in e:
                d.text((c[0], c[1] + 15), f"WL {e['wl'] / 1000:.1f} mm", fill=(60, 60, 55, 255), font=small,
                       anchor="mm", stroke_width=2, stroke_fill=(255, 255, 255, 200))


def panel_routing(img, v, sess, rep, fnt, small, layer=None):
    d = ImageDraw.Draw(img, "RGBA")
    base(d, v, sess, fnt)
    rd = sess.rd
    if rd and rd.cong:
        c = rd.cong
        vals = c.ratio[layer] if layer else c.total
        hm = Image.new("RGBA", (c.nx, c.ny))
        hm.putdata([A.ramp(vals[(c.ny - 1 - j) * c.nx + i]) for j in range(c.ny) for i in range(c.nx)])
        a = v.p(c.xs[0], c.ys[-1])
        b = v.p(c.xs[-1], c.ys[0])
        hm = hm.resize((max(1, round(b[0] - a[0])), max(1, round(b[1] - a[1]))), Image.NEAREST)
        img.paste(hm, (round(a[0]), round(a[1])), hm)
        d = ImageDraw.Draw(img, "RGBA")
    macro_boxes(d, v, sess, rep["macros"], small, labels=True)
    if rd:
        for m in rd.markers:
            x = (m["box"][0] + m["box"][2]) / 2
            y = (m["box"][1] + m["box"][3]) / 2
            px, py = v.p(x, y)
            if m["src"] == "DRT":
                d.line([px - 4, py - 4, px + 4, py + 4], fill=(0, 0, 0, 255), width=2)
                d.line([px - 4, py + 4, px + 4, py - 4], fill=(0, 0, 0, 255), width=2)
            elif m["src"] == "antenna":
                d.polygon([(px, py - 5), (px - 5, py + 4), (px + 5, py + 4)], fill=(31, 119, 180, 220),
                          outline=(255, 255, 255, 255))
            else:
                d.rectangle([px - 3.5, py - 3.5, px + 3.5, py + 3.5], fill=(255, 127, 14, 230),
                            outline=(120, 50, 0, 255))
        if rd.timing:
            paths = rd.timing["paths"]
            bad = [p for p in paths if p["slack"] < 0] or paths[:20]
            for p in bad:
                if p.get("end_xy"):
                    px, py = v.p(*p["end_xy"])
                    rr = 7 if p["slack"] < 0 else 4
                    d.ellipse([px - rr, py - rr, px + rr, py + rr], outline=(148, 103, 189, 255), width=3)
    cg = rep.get("congestion")
    if cg:
        hs = cg["by_layer"].get(layer, []) if layer else cg["hotspots"]
        for n, h in enumerate(hs, 1):
            px, py = v.p(h["x"], h["y"])
            d.ellipse([px - 11, py - 11, px + 11, py + 11], fill=(255, 255, 255, 220), outline=(0, 0, 0, 255),
                      width=2)
            d.text((px, py), str(n), fill=(0, 0, 0, 255), font=small, anchor="mm")


def render(path, sess, rep, layer=None):
    fp = sess.fp
    die = fp["die"]
    ph = PANEL_W * (die[3] - die[1]) / (die[2] - die[0])
    W = 2 * PANEL_W + 3 * MARGIN
    H = int(ph + 2 * MARGIN + 34 + LEGEND_H)
    img = Image.new("RGB", (W, H), (244, 244, 242))
    fnt, small, big = font(15), font(12), font(20)
    top = MARGIN + 34
    vl = View(die, MARGIN, top, PANEL_W, ph)
    vr = View(die, 2 * MARGIN + PANEL_W, top, PANEL_W, ph)
    panel_placement(img, vl, sess, rep, fnt, small)
    panel_routing(img, vr, sess, rep, fnt, small, layer)
    d = ImageDraw.Draw(img, "RGBA")
    src = rep.get("sources") or {}
    d.text((MARGIN, MARGIN), f"Placement: {rep['macros_file']}  -  cells from {src.get('def')} ({rep['run']})",
           fill=(20, 20, 20, 255), font=big)
    cong = "all layers" if not layer else layer
    d.text((2 * MARGIN + PANEL_W, MARGIN), f"Routing: GRT congestion ({cong}), DRC, antenna, timing  -  {rep['run']}",
           fill=(20, 20, 20, 255), font=big)
    y = top + ph + 12
    x = MARGIN
    for g in sess.run.get("groups", []):
        if not g["n"]:
            continue
        d.rectangle([x, y + 2, x + 12, y + 14], fill=hex_rgb(g["color"]) + (255,))
        d.text((x + 16, y), g["name"], fill=(30, 30, 30, 255), font=small)
        x += 26 + d.textlength(g["name"], font=small)
    y2 = y + 24
    notes = [
        "Solid line: macro to its block's cell centroid (dot).  Dotted line: to the centroid of the cells its "
        "signal nets reach (x).  Dots on the edges: signal pins.",
        "Red outline: a hard-rule failure (see Hard checks).  Green dashed outline and arrow: the suggested "
        "orientation/move.  WL: HPWL of its signal nets + pin detour.",
    ]
    for t in notes:
        d.text((MARGIN, y2), t, fill=(60, 60, 60, 255), font=small)
        y2 += 18
    x = 2 * MARGIN + PANEL_W
    for i in range(0, 126):
        v = i / 100
        d.rectangle([x + i * 2, y, x + i * 2 + 2, y + 14], fill=A.ramp(v)[:3] + (255,) if A.ramp(v)[3] else
                    (255, 255, 255, 255))
    for v in (0.5, 0.75, 0.9, 1.0, 1.25):
        d.text((x + v * 200, y + 16), f"{v * 100:.0f}%", fill=(40, 40, 40, 255), font=small, anchor="ma")
    d.rectangle([x + 270, y, x + 284, y + 14], fill=A.BLOCKED[:3] + (120,))
    d.text((x + 288, y), "no tracks (macro, strap)", fill=(40, 40, 40, 255), font=small)
    lx = x + 470
    items = [("x", "detailed-route marker"), ("sq", "KLayout DRC"), ("tri", "antenna"),
             ("o", "setup end point (big: failing)"), ("n", "congestion hot spot #n")]
    for kind, t in items:
        cx, cy = lx + 6, y + 7
        if kind == "x":
            d.line([cx - 4, cy - 4, cx + 4, cy + 4], fill=(0, 0, 0, 255), width=2)
            d.line([cx - 4, cy + 4, cx + 4, cy - 4], fill=(0, 0, 0, 255), width=2)
        elif kind == "sq":
            d.rectangle([cx - 4, cy - 4, cx + 4, cy + 4], fill=(255, 127, 14, 255))
        elif kind == "tri":
            d.polygon([(cx, cy - 5), (cx - 5, cy + 4), (cx + 5, cy + 4)], fill=(31, 119, 180, 255))
        elif kind == "o":
            d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], outline=(148, 103, 189, 255), width=3)
        else:
            d.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=2)
            d.text((cx, cy), "n", fill=(0, 0, 0, 255), font=small, anchor="mm")
        d.text((lx + 16, y), t, fill=(30, 30, 30, 255), font=small)
        lx += 30 + d.textlength(t, font=small)
    y3 = y + 40
    cg = rep.get("congestion")
    lines = []
    if cg:
        lines.append(f"Congestion: {cg['source']}.  " + "  ".join(
            f"{l} {v['usage'] * 100:.0f}% used, {v['gcells_overflow']} overflow" for l, v in cg["layers"].items()
            if v["usage"] is not None))
    dr = rep.get("detailed_routing")
    if dr:
        log = dr.get("log") or {}
        lines.append(f"Detailed routing: {dr['markers']} markers"
                     + (f", log {log.get('violations')} violations after iteration {log.get('iteration')}" if log else "")
                     + ("" if not log or log.get("done") else " (running)"))
    t = rep.get("timing")
    if t:
        lines.append(f"Setup ({t['corner']}): worst slack {t['worst_slack']:.3f} ns")
    for ln in lines:
        d.text((x, y3), ln, fill=(40, 40, 40, 255), font=small)
        y3 += 18
    img.save(path)

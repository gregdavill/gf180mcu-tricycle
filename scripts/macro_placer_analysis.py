"""Routability analysis for the macro placer (scripts/macro_placer.py).

Pure Python (no third-party modules). Reads a LibreLane run directory:

  global routing   */NN-openroad-globalrouting/chip_top.odb (gcell capacity
                   and usage, through scripts/macro_placer_odb.py under
                   OpenROAD's Python, cached) and after_grt.guide (the routed
                   demand per gcell, to tell congestion from blockage)
  detailed route   */NN-openroad-detailedrouting/chip_top.drc (markers) or,
                   while it is still running, the last iteration's
                   violation table from its log
  KLayout          */NN-klayout-drc/reports/drc.klayout.lyrdb and
                   */NN-klayout-antenna/reports/antenna.klayout.lyrdb
  STA              */NN-openroad-stapostpnr/max_*/max.rpt (else the newest
                   stamidpnr max.rpt): the failing or near-failing setup
                   endpoints

and evaluates a macro placement against it: pin access and wirelength of
each macro's signal nets (cells held where the run placed them), the pin
sides, the congestion in a ring around each macro, the hard placement rules
(check()), and suggested moves.
"""

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
RING = 40.0
NEAR = 60.0
HOT_SEP = 100.0
DETOUR_TOL = 1.0

RAMP = [(0.0, (255, 255, 255, 0)), (0.5, (255, 237, 160, 70)), (0.75, (254, 178, 76, 150)),
        (0.9, (240, 59, 32, 200)), (1.0, (189, 0, 38, 225)), (1.25, (100, 0, 110, 240))]
BLOCKED = (110, 110, 110, 30)


def ramp(v):
    if v < 0:
        return BLOCKED
    if v <= RAMP[0][0]:
        return RAMP[0][1]
    for (a, ca), (b, cb) in zip(RAMP, RAMP[1:]):
        if v <= b:
            t = (v - a) / (b - a)
            return tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))
    return RAMP[-1][1]


TURNED = ("W", "E", "FW", "FE")


def dims(m, o=None):
    o = o or m["orient"]
    return (m["h"], m["w"]) if o in TURNED else (m["w"], m["h"])


def rect(m, x=None, y=None, o=None):
    w, h = dims(m, o)
    x = m["x"] if x is None else x
    y = m["y"] if y is None else y
    return (x, y, x + w, y + h)


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def xform(m, px, py, o=None):
    """Master coordinates to an offset from the placed lower-left corner"""
    w, h = m["w"], m["h"]
    return {"N": (px, py), "S": (w - px, h - py), "FN": (w - px, py), "FS": (px, h - py),
            "W": (h - py, px), "E": (py, w - px), "FE": (h - py, w - px), "FW": (py, px),
            }.get(o or m["orient"], (px, py))


def side_of(r, x, y):
    d = {"L": x - r[0], "R": r[2] - x, "B": y - r[1], "T": r[3] - y}
    return min(d, key=d.get)


def label(inst, owner=None):
    """Short macro name: owner block and part"""
    part = ("RX FIFO" if ".u_rx." in inst else "IMEM" if ".u_imem." in inst else
            "TX FIFO" if ".u_tx." in inst else "SRAM" if ".u_sram." in inst else
            "ROM" if ".u_rom." in inst else inst.split(".")[-1])
    g = re.search(r"u_gram\.g_mem\[(\d+)\]", inst)
    if g:
        return f"GRAM {g.group(1)}"
    return f"{owner} {part}" if owner else part


def vstraps(core, vgrid):
    out = []
    if not vgrid:
        return out
    x = vgrid["x0"] + vgrid["offset"]
    while x < core[2]:
        out.append(("VDD", x, vgrid["width"]))
        out.append(("VSS", x + vgrid["width"] + vgrid["spacing"], vgrid["width"]))
        x += vgrid["pitch"]
    return out


def check(fp, macros, straps, vgrid, only=None):
    """Per macro, the hard-rule issues as (code, message). straps: the run's
    Metal5 straps (None: the PDN rules are skipped). only: index set to check
    (overlaps are still against every macro)"""
    out = [[] for _ in macros]
    hx, hy = fp["halo"]
    ph0, ph = fp["pdn_halo"]
    core = fp["core"]
    vs = vstraps(core, vgrid)
    lab = lambda m: m.get("label") or label(m["inst"], m.get("owner"))
    rects = [rect(m) for m in macros]
    for i, a in enumerate(macros):
        if only is not None and i not in only:
            continue
        ra = rects[i]
        grown = (ra[0] - hx, ra[1] - hy, ra[2] + hx, ra[3] + hy)
        for j, b in enumerate(macros):
            if j == i:
                continue
            rb = rects[j]
            if overlap(grown, rb) or overlap((rb[0] - hx, rb[1] - hy, rb[2] + hx, rb[3] + hy), ra):
                out[i].append(("overlap", f"overlaps {lab(b)} (with halo)"))
        if not a["movable"]:
            continue
        if ra[0] < core[0] or ra[1] < core[1] or ra[2] > core[2] or ra[3] > core[3]:
            out[i].append(("outside", "outside the core area"))
        n = sum(1 for x, y in fp.get("iob", []) if grown[0] < x < grown[2] and grown[1] < y < grown[3])
        if n:
            out[i].append(("iob", f"{n} pad I/O cell(s) under it"))
        if straps is None:
            continue

        def full(net):
            return any(s["net"] == net and s["y"] - s["w"] / 2 >= ra[1] and s["y"] + s["w"] / 2 <= ra[3]
                       and s["x0"] <= ra[0] and s["x1"] >= ra[2] for s in straps)
        if not full("VDD") or not full("VSS"):
            out[i].append(("pdn-pair", "no full Metal5 VDD+VSS pair over it (PDN)"))
        for e, up in ((ra[1] - ph, False), (ra[3] + ph, True)):
            hit = None
            for s in straps:
                if s["x0"] > ra[2] or s["x1"] < ra[0]:
                    continue
                lo, hi = s["y"] - s["w"] / 2, s["y"] + s["w"] / 2
                o = hi - max(lo, e) if up else min(hi, e) - lo
                if 0 < o < 1.0:
                    hit = s
                    break
            if hit:
                out[i].append(("PDN-0110", f"PDN halo edge (y {e:.1f}) clips a Metal5 {hit['net']} strap: "
                                           f"move >=1 um (PDN-0110)"))
                break
        if vgrid:
            def strap_in(lo, hi):
                return any(x - w / 2 >= lo and x + w / 2 <= hi for _, x, w in vs)
            for j, b in enumerate(macros):
                rb = rects[j]
                if j == i or rb[0] < ra[2] or rb[1] >= ra[3] or rb[3] <= ra[1]:
                    continue
                gap = rb[0] - ra[2]
                if gap <= 2 * hx or gap > 300:
                    continue
                if not strap_in(ra[2] + ph0, rb[0] - ph0):
                    msg = (f"{gap:.1f} um column to {lab(b)} holds no whole Metal4 strap: pdngen may fail "
                           f"to power it (PDN-0179); close to <= {2 * hx:g} um or widen")
                    out[i].append(("PDN-0179", msg))
                    if only is None or j in only:
                        out[j].append(("PDN-0179", msg))
            for gap, lo, hi, side in ((ra[0] - core[0], core[0], ra[0] - ph0, "left"),
                                      (core[2] - ra[2], ra[2] + ph0, core[2], "right")):
                if hx < gap <= 300 and not strap_in(lo, hi):
                    out[i].append(("PSM-0069", f"{gap:.1f} um column to the core's {side} edge holds no whole "
                                               f"Metal4 strap: its rows go unpowered (PSM-0069); close to "
                                               f"<= {hx:g} um or widen"))
        if a["orient"] in TURNED and a.get("power"):
            ends = []
            for p in a["power"]:
                x0, y0 = xform(a, p[0], p[1])
                x1, y1 = xform(a, p[2], p[3])
                lo, hi = a["y"] + min(y0, y1), a["y"] + max(y0, y1)
                for s in straps:
                    o = min(hi, s["y"] + s["w"] / 2) - max(lo, s["y"] - s["w"] / 2)
                    if 0 < o < 1.0:
                        ends.append(f"{s['net']} strap at y {s['y'] - s['w'] / 2:.1f}-{s['y'] + s['w'] / 2:.1f}")
            if ends:
                out[i].append(("PDN-0110", f"Metal5 {ends[0]} grazes the end of its Metal3 stripes: "
                                           f"move >=1 um in y (PDN-0110)"))
    return [list(dict.fromkeys(o)) for o in out]


def strap_overlap(m, straps, pdn_halo):
    """Metal5 straps over a macro: whole ones, and the ones its PDN halo cuts"""
    r = rect(m)
    ph = pdn_halo[1]
    whole, cut = [], []
    for s in straps or []:
        if s["x1"] < r[0] or s["x0"] > r[2]:
            continue
        lo, hi = s["y"] - s["w"] / 2, s["y"] + s["w"] / 2
        if lo >= r[1] and hi <= r[3]:
            whole.append(s["net"])
        elif hi > r[1] - ph and lo < r[3] + ph:
            cut.append(f"{s['net']} y {lo:.1f}-{hi:.1f}")
    return whole, cut


def steps(run):
    return sorted((p for p in Path(run).glob("[0-9]*-*") if p.is_dir()),
                  key=lambda p: int(p.name.split("-")[0]))


def run_files(run):
    """The files of a run the analysis uses (whichever exist)"""
    run = Path(run)
    st = steps(run)

    def last(pred, rel=None):
        for p in reversed(st):
            if pred(p.name.split("-", 1)[1]) and (rel is None or (p / rel).exists()):
                return p / rel if rel else p
        return None

    gpl = next((int(p.name.split("-")[0]) for p in st if "globalplacement" in p.name), None)
    f = {"run": run}
    defs = [p / "chip_top.def" for p in st
            if gpl is not None and int(p.name.split("-")[0]) > gpl and (p / "chip_top.def").exists()]
    f["def"] = defs[-1] if defs else None
    grt = last(lambda n: n == "openroad-globalrouting", "chip_top.odb")
    f["grt_odb"] = grt
    f["guide"] = grt.parent / "after_grt.guide" if grt and (grt.parent / "after_grt.guide").exists() else None
    if grt is None:
        f["odb"] = next((p / "chip_top.odb" for p in reversed(st) if (p / "chip_top.odb").exists()), None)
    else:
        f["odb"] = grt
    drt = last(lambda n: n.startswith("openroad-detailedrouting"))
    f["drt_dir"] = drt
    f["drt_drc"] = None
    f["drt_log"] = None
    if drt:
        logs = sorted(drt.glob("*.log"))
        f["drt_log"] = logs[0] if logs else None
        if (drt / "chip_top.drc").exists():
            f["drt_drc"] = drt / "chip_top.drc"
        else:
            its = sorted(drt.glob("drt-run-*/chip_top.drc"), key=lambda p: p.stat().st_mtime)
            f["drt_drc"] = its[-1] if its else None
    f["klayout_drc"] = last(lambda n: n == "klayout-drc", "reports/drc.klayout.lyrdb")
    f["antenna"] = last(lambda n: n == "klayout-antenna", "reports/antenna.klayout.lyrdb")
    f["or_antenna"] = last(lambda n: n.startswith("openroad-checkantennas"), "reports/antenna.rpt")
    sta = last(lambda n: n.startswith("openroad-stapostpnr"))
    f["sta"] = sorted(sta.glob("max_*/max.rpt")) if sta else []
    if not f["sta"]:
        mid = last(lambda n: n.startswith("openroad-stamidpnr"), "max.rpt")
        f["sta"] = [mid] if mid else []
    return f


def run_of(path):
    """The run directory a step file belongs to"""
    p = Path(path).resolve()
    for q in [p] + list(p.parents):
        if q.parent.name == "runs":
            return q
    return None


def cache_dir():
    d = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "macro_placer"
    d.mkdir(parents=True, exist_ok=True)
    return d


def odb_data(odb, log=print):
    if odb is None:
        return None
    odb = Path(odb)
    tool = SCRIPTS / "macro_placer_odb.py"
    key = hashlib.sha1(f"{odb.resolve()}:{odb.stat().st_mtime}:{tool.stat().st_mtime}".encode()).hexdigest()[:20]
    out = cache_dir() / f"{key}.json"
    if not out.exists():
        exe = shutil.which("openroad")
        if not exe:
            log("openroad not on PATH (run in the nix shell): no congestion, nets or pins")
            return None
        log(f"reading {odb} with OpenROAD ...")
        tmp = out.with_suffix(".tmp")
        r = subprocess.run([exe, "-no_init", "-no_splash", "-python", "-exit", str(tool), str(odb), str(tmp)],
                           capture_output=True, text=True, timeout=900)
        if r.returncode or not tmp.exists():
            log(f"OpenROAD failed on {odb}:\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
            return None
        tmp.rename(out)
    return json.loads(out.read_text())


class Congestion:
    """Per gcell and routing layer: the routed demand (from the guides) over
    the tracks left after blockages (macros, straps, the router's layer
    derating). The ODB's usage counts blockages too; the guides give the
    demand, so blocked = usage - demand. Without guides, usage / capacity."""

    def __init__(self, gc, guide=None):
        self.xs, self.ys = gc["xs"], gc["ys"]
        self.nx, self.ny = len(self.xs) - 1, len(self.ys) - 1
        self.layers = list(gc["layers"])
        n = self.nx * self.ny
        self.demand = {l: [0] * n for l in self.layers}
        self.from_guide = False
        if guide and Path(guide).exists():
            self._guides(guide, gc)
            self.from_guide = True
        self.ratio = {}
        self.avail = {}
        for l in self.layers:
            cap, use, dem = gc["layers"][l]["cap"], gc["layers"][l]["use"], self.demand[l]
            r, av = [-1.0] * n, [0] * n
            for k in range(n):
                if self.from_guide:
                    a = cap[k] - max(0, use[k] - dem[k])
                    av[k] = a
                    if a > 0:
                        r[k] = dem[k] / a
                    elif dem[k] > 0:
                        r[k] = 9.99
                else:
                    av[k] = cap[k]
                    dem[k] = use[k]
                    if cap[k]:
                        r[k] = use[k] / cap[k]
            self.ratio[l], self.avail[l] = r, av
        self.worst = [max(self.ratio[l][k] for l in self.layers) for k in range(n)]
        self.total = [-1.0] * n
        for k in range(n):
            a = sum(self.avail[l][k] for l in self.layers if self.avail[l][k] > 0)
            if a > 0:
                self.total[k] = sum(self.demand[l][k] for l in self.layers if self.avail[l][k] > 0) / a
        self.overflow = {l: sum(1 for k in range(n) if self.demand[l][k] > self.avail[l][k] and self.ratio[l][k] >= 0)
                         for l in self.layers}

    def _guides(self, guide, gc):
        """Demand per gcell edge from the guides: a wire along its layer's
        direction uses one track on each gcell edge it crosses (attributed
        to the gcell below/left of the edge), as the router counts it"""
        x0g, y0g = self.xs[0], self.ys[0]
        pitch_x = self.xs[1] - self.xs[0]
        pitch_y = self.ys[1] - self.ys[0]
        dbu = None
        vert = {l for l in self.layers if gc.get("dirs", {}).get(l, "") == "VERTICAL"}
        nx = self.nx
        with open(guide) as f:
            for line in f:
                t = line.split()
                if len(t) != 5:
                    continue
                l = t[4]
                d = self.demand.get(l)
                if d is None:
                    continue
                if dbu is None:
                    dbu = gc.get("dbu", 2000.0)
                    gx, gy = round(pitch_x * dbu), round(pitch_y * dbu)
                    ox, oy = round(x0g * dbu), round(y0g * dbu)
                x0, y0, x1, y1 = int(t[0]), int(t[1]), int(t[2]), int(t[3])
                i0, i1 = (x0 - ox) // gx, (x1 - 1 - ox) // gx
                j0, j1 = (y0 - oy) // gy, (y1 - 1 - oy) // gy
                i1, j1 = min(i1, nx - 1), min(j1, self.ny - 1)
                if l in vert:
                    for j in range(j0, j1):
                        for i in range(i0, i1 + 1):
                            d[j * nx + i] += 1
                else:
                    for j in range(j0, j1 + 1):
                        row = j * nx
                        for i in range(i0, i1):
                            d[row + i] += 1

    def index(self, x, y):
        i = int((x - self.xs[0]) / (self.xs[1] - self.xs[0]))
        j = int((y - self.ys[0]) / (self.ys[1] - self.ys[0]))
        return min(max(i, 0), self.nx - 1), min(max(j, 0), self.ny - 1)

    def cells_in(self, r, hole=None):
        i0, j0 = self.index(r[0], r[1])
        i1, j1 = self.index(r[2], r[3])
        for j in range(j0, j1 + 1):
            yc = (self.ys[j] + self.ys[j + 1]) / 2
            for i in range(i0, i1 + 1):
                xc = (self.xs[i] + self.xs[i + 1]) / 2
                if hole and hole[0] <= xc <= hole[2] and hole[1] <= yc <= hole[3]:
                    continue
                yield j * self.nx + i

    def stats(self, r, hole=None):
        """In r (minus hole): average of the all-layer ratio, share of
        gcells with some layer >= 90%, per-layer average"""
        tot, sat, n = 0.0, 0, 0
        per = {l: [0.0, 0] for l in self.layers}
        for k in self.cells_in(r, hole):
            t = self.total[k]
            if t < 0:
                continue
            n += 1
            tot += t
            sat += self.worst[k] >= 0.9
            for l in self.layers:
                v = self.ratio[l][k]
                if v >= 0:
                    per[l][0] += v
                    per[l][1] += 1
        if not n:
            return None
        return {"avg": tot / n, "sat": sat / n, "layers": {l: (v / c if c else 0.0) for l, (v, c) in per.items()}}

    def hotspots(self, n=10, where=None, layer=None):
        """Peaks of the all-layer ratio (or one layer's), averaged over 3 x 3
        gcells, at least HOT_SEP apart"""
        nx, ny = self.nx, self.ny
        src = self.ratio[layer] if layer else self.total
        sm = []
        for j in range(1, ny - 1):
            for i in range(1, nx - 1):
                s, c = 0.0, 0
                for dj in (-1, 0, 1):
                    row = (j + dj) * nx
                    for di in (-1, 0, 1):
                        w = src[row + i + di]
                        if w >= 0:
                            s += w
                            c += 1
                if c >= 5:
                    sm.append((s / c, i, j))
        sm.sort(reverse=True)
        out = []
        for v, i, j in sm:
            x, y = (self.xs[i] + self.xs[i + 1]) / 2, (self.ys[j] + self.ys[j + 1]) / 2
            if any(math.hypot(x - h["x"], y - h["y"]) < HOT_SEP for h in out):
                continue
            layers = {}
            for l in self.layers:
                vals = [self.ratio[l][(j + dj) * nx + i + di] for dj in (-1, 0, 1) for di in (-1, 0, 1)]
                vals = [q for q in vals if q >= 0]
                if vals:
                    layers[l] = round(sum(vals) / len(vals), 2)
            h = {"x": round(x, 1), "y": round(y, 1), "ratio": round(v, 3), "layers": layers}
            if where:
                h["where"] = where(x, y)
            out.append(h)
            if len(out) >= n:
                break
        return out

    def summary(self):
        out = {}
        for l in self.layers:
            r, d, a = self.ratio[l], self.demand[l], self.avail[l]
            tot_d = sum(d)
            tot_a = sum(a[k] for k in range(len(a)) if a[k] > 0)
            out[l] = {"usage": round(tot_d / tot_a, 4) if tot_a else None,
                      "gcells_over_90pct": sum(1 for v in r if v >= 0.9),
                      "gcells_overflow": self.overflow[l]}
        return out


NUM = r"(-?\d+(?:\.\d+)?(?:e[-+]?\d+)?)"


def lyrdb_markers(path, src, limit=20000):
    out = []
    cat = None
    for ev, el in ET.iterparse(str(path), events=("end",)):
        if el.tag != "item":
            continue
        c = el.findtext("category") or ""
        cat = c.strip().strip("'")
        v = el.find("values")
        geom = v.findtext("value") if v is not None else None
        el.clear()
        if not geom:
            continue
        pts = [(float(a), float(b)) for a, b in re.findall(NUM + "," + NUM, geom)]
        if not pts:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append({"src": src, "cat": cat, "layer": None, "box": [min(xs), min(ys), max(xs), max(ys)]})
        if len(out) >= limit:
            break
    return out


def drt_markers(path):
    """OpenROAD detailed-route report (chip_top.drc)"""
    out, typ, srcs = [], None, ""
    rx = re.compile(r"bbox = \( " + NUM + ", " + NUM + r" \) - \( " + NUM + ", " + NUM + r" \) on Layer (\S+)")
    for line in Path(path).read_text(errors="replace").splitlines():
        s = line.strip()
        if s.startswith("violation type:"):
            typ = s.split(":", 1)[1].strip()
        elif s.startswith("srcs:"):
            srcs = s.split(":", 1)[1].strip()
        else:
            m = rx.search(s)
            if m:
                x0, y0, x1, y1 = (float(m.group(k)) for k in range(1, 5))
                out.append({"src": "DRT", "cat": typ, "layer": m.group(5), "box": [x0, y0, x1, y1],
                            "nets": srcs[:200]})
    return out


def drt_log(path):
    """Detailed-routing progress from its log: per pass (LibreLane may run
    the router more than once), the violations after each iteration and
    the shorts per layer; the last iteration's full table"""
    if not path or not Path(path).exists():
        return None
    text = Path(path).read_text(errors="replace")
    ev = re.compile(r"Start (\d+)(?:st|nd|rd|th) \w+ iteration|Number of violations = (\d+)\.?\n"
                    r"(?:(Viol/Layer[^\n]*\n(?:[A-Za-z][^\n\[]*\d\n)+))?")
    passes, it = [], None
    for m in ev.finditer(text):
        if m.group(1) is not None:
            it = int(m.group(1))
            if it == 0 or not passes:
                passes.append([])
            continue
        table = {}
        if m.group(3):
            rows = m.group(3).splitlines()
            cols = rows[0].split()[1:]
            for row in rows[1:]:
                parts = row.rsplit(None, len(cols))
                if len(parts) == len(cols) + 1:
                    vals = {c: int(n) for c, n in zip(cols, parts[1:]) if n.isdigit() and int(n)}
                    if vals:
                        table[parts[0].strip()] = vals
        if not passes:
            passes.append([])
        passes[-1].append({"iteration": it, "violations": int(m.group(2)), "table": table})
    if not passes or not passes[-1]:
        return {"passes": [], "violations": None, "table": {}, "done": False}
    last = passes[-1][-1]
    tail = text[text.rfind("Number of violations"):]
    out = {"passes": [[{"iteration": e["iteration"], "violations": e["violations"],
                        "shorts": e["table"].get("Short", {})} for e in p] for p in passes],
           "iteration": last["iteration"], "violations": last["violations"], "table": last["table"],
           "done": "Total wire length" in tail and "Completing" not in tail}
    p = re.findall(r"Completing (\d+)% with (\d+) violations", tail)
    if p and not out["done"]:
        out["progress"] = f"{p[-1][0]}% of the next iteration, {p[-1][1]} violations"
    return out


def drt_story(d):
    """One line per detailed-routing pass"""
    out = []
    for n, p in enumerate(d.get("passes", []), 1):
        if not p:
            continue
        sh = [(e["iteration"], sum(e["shorts"].values()), e["shorts"]) for e in p]
        peak_layer = {}
        for _, _, per in sh:
            for l, v in per.items():
                peak_layer[l] = max(peak_layer.get(l, 0), v)
        main = max(peak_layer, key=peak_layer.get) if peak_layer else None
        trail = ""
        if main:
            pts = [(e["iteration"], e["shorts"].get(main, 0)) for e in p]
            pick = [pts[0]] + [q for q in pts[1:-1] if 100 <= q[1] <= 400][:3] + [pts[-1]]
            trail = f"; {main} shorts " + " -> ".join(f"{v} (it {i})" for i, v in pick)
        out.append(f"pass {n}: {p[0]['violations']} -> {p[-1]['violations']} violations in {len(p)} "
                   f"iterations{trail}")
    return out


def sta_paths(rpts, limit=400):
    """Setup paths of the worst corner: startpoint, endpoint, slack"""
    best = None
    for rpt in rpts:
        paths, cur = [], {}
        with open(rpt, errors="replace") as f:
            for line in f:
                if line.startswith("Startpoint:"):
                    cur = {"start": line.split(":", 1)[1].split("(")[0].strip()}
                elif line.startswith("Endpoint:"):
                    cur["end"] = line.split(":", 1)[1].split("(")[0].strip()
                elif "slack (" in line and "end" in cur:
                    try:
                        cur["slack"] = float(line.split()[0])
                    except ValueError:
                        continue
                    paths.append(cur)
                    cur = {}
        if not paths:
            continue
        paths.sort(key=lambda p: p["slack"])
        corner = Path(rpt).parent.name
        if best is None or paths[0]["slack"] < best[1][0]["slack"]:
            best = (corner, paths[:limit])
    return best


class RunData:
    def __init__(self, run, def_cells=None, log=print):
        self.files = run_files(run)
        self.log = log
        self.odb = odb_data(self.files["odb"], log)
        self.cong = None
        if self.odb and self.odb.get("gcell"):
            gc = dict(self.odb["gcell"])
            gc["dbu"] = self.odb["dbu"]
            gc["dirs"] = {l["name"]: l["dir"] for l in self.odb["layers"]}
            guide = self.files["guide"] if self.files["odb"] == self.files["grt_odb"] else None
            self.cong = Congestion(gc, guide)
        self.markers = []
        self.drc_counts = {}
        if self.files["drt_drc"]:
            self.markers += drt_markers(self.files["drt_drc"])
        self.drt = drt_log(self.files["drt_log"])
        for key, src in (("klayout_drc", "KLayout DRC"), ("antenna", "antenna")):
            if self.files[key]:
                self.markers += lyrdb_markers(self.files[key], src)
        for m in self.markers:
            k = (m["src"], m["cat"] + (f" {m['layer']}" if m["layer"] else ""))
            self.drc_counts[k] = self.drc_counts.get(k, 0) + 1
        self.timing = None
        if self.files["sta"]:
            r = sta_paths(self.files["sta"])
            if r:
                corner, paths = r
                pos = def_cells or {}
                for p in paths:
                    for k in ("start", "end"):
                        name = p[k].replace("\\", "").split("/")[0]
                        p[k + "_xy"] = pos.get(name)
                self.timing = {"corner": corner, "paths": paths,
                               "source": str(self.files["sta"][0].parent.parent.name)}

    def sources(self):
        f = self.files
        rel = lambda p: f"{p.parent.name}/{p.name}" if p else None
        return {"run": f["run"].name, "def": rel(f["def"]), "odb": rel(f["odb"]),
                "guide": rel(f["guide"]), "drt_drc": rel(f["drt_drc"]), "drt_log": rel(f["drt_log"]),
                "klayout_drc": rel(f["klayout_drc"]), "antenna": rel(f["antenna"]),
                "sta": self.timing["source"] + "/" + self.timing["corner"] if self.timing else None,
                "congestion": ("demand (guides) / tracks left after blockages" if self.cong and self.cong.from_guide
                               else "ODB usage / capacity (blockages included)" if self.cong else None)}


class Model:
    """Macro signal nets with the cells where the run placed them. A macro
    pin's access point is its rectangle's middle on the macro edge it sits
    on. Wirelength per net is the half-perimeter of its pins' bbox (the
    other pins are held), plus a detour for each macro pin whose net lies
    behind the pin's edge: the wire has to go round the macro's corner"""

    def __init__(self, fp, run, rd):
        self.fp, self.run, self.rd = fp, run or {}, rd
        self.groups = {g["name"]: g for g in self.run.get("groups", [])}
        self.access = {}
        self.nets = []
        self.by_macro = {}
        if rd and rd.odb:
            for inst, om in rd.odb["macros"].items():
                acc = {}
                w, h = om["w"], om["h"]
                for pin, (x0, y0, x1, y1) in om["pins"].items():
                    d = {"L": x0, "R": w - x1, "B": y0, "T": h - y1}
                    s = min(d, key=d.get)
                    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                    acc[pin] = {"L": (0.0, cy), "R": (w, cy), "B": (cx, 0.0), "T": (cx, h)}[s]
                self.access[inst] = acc
            for n in rd.odb["nets"]:
                if n["sig"] != "SIGNAL":
                    continue
                pins = [(i, p) for i, p in n["macro_pins"] if p in self.access.get(i, {})]
                if not pins:
                    continue
                k = len(self.nets)
                self.nets.append({"net": n["net"], "pins": pins, "n": n["n"], "bbox": n.get("bbox"),
                                  "centroid": n.get("centroid")})
                for i in {i for i, _ in pins}:
                    self.by_macro.setdefault(i, []).append(k)

    def ok(self):
        return bool(self.nets)

    def pin_xy(self, m, pin, x=None, y=None, o=None):
        ax, ay = self.access[m["inst"]][pin]
        dx, dy = xform(m, ax, ay, o)
        return (m["x"] if x is None else x) + dx, (m["y"] if y is None else y) + dy

    def prepare(self, m, pos):
        """The macro's nets with everything else held: per net, the bbox
        of its other pins, and per pin of this macro its access point and
        the centroid of the net's other pins"""
        items = []
        for k in self.by_macro.get(m["inst"], []):
            n = self.nets[k]
            bb = list(n["bbox"]) if n["bbox"] else [math.inf, math.inf, -math.inf, -math.inf]
            tx = ty = 0.0
            c = 0
            if n["centroid"]:
                tx, ty, c = n["centroid"][0] * n["n"], n["centroid"][1] * n["n"], n["n"]
            own = []
            for inst, pin in n["pins"]:
                if inst == m["inst"]:
                    own.append(self.access[inst][pin])
                    continue
                qx, qy = self.pin_xy(pos[inst], pin)
                bb = [min(bb[0], qx), min(bb[1], qy), max(bb[2], qx), max(bb[3], qy)]
                tx, ty, c = tx + qx, ty + qy, c + 1
            items.append((bb, own, (tx / c, ty / c) if c else None))
        return items

    def cost(self, items, m, x, y, o):
        """(hpwl, detour) of prepared nets with the macro at x, y, o"""
        r = rect(m, x, y, o)
        h = d = 0.0
        for bb, own, t in items:
            x0, y0, x1, y1 = bb
            for ax, ay in own:
                dx, dy = xform(m, ax, ay, o)
                px, py = x + dx, y + dy
                x0, y0, x1, y1 = min(x0, px), min(y0, py), max(x1, px), max(y1, py)
                if t:
                    d += self._detour(r, px, py, t[0], t[1])
            h += (x1 - x0) + (y1 - y0)
        return h, d

    def macro_cost(self, m, pos, x=None, y=None, o=None, items=None):
        items = items if items is not None else self.prepare(m, pos)
        return self.cost(items, m, m["x"] if x is None else x, m["y"] if y is None else y, o or m["orient"])

    @staticmethod
    def _detour(r, px, py, tx, ty):
        s = side_of(r, px, py)
        if s in ("B", "T"):
            behind = ty > py + DETOUR_TOL if s == "B" else ty < py - DETOUR_TOL
            if not behind:
                return 0.0
            lo, hi = min(px, tx), max(px, tx)
            return 2 * max(0.0, min(lo - r[0], r[2] - hi))
        behind = tx > px + DETOUR_TOL if s == "L" else tx < px - DETOUR_TOL
        if not behind:
            return 0.0
        lo, hi = min(py, ty), max(py, ty)
        return 2 * max(0.0, min(lo - r[1], r[3] - hi))

    def pin_sides(self, m, pos):
        """Per placed side: pins, and pins whose net lies behind the edge"""
        r = rect(m)
        out = {}
        for k in self.by_macro.get(m["inst"], []):
            n = self.nets[k]
            for inst, pin in n["pins"]:
                if inst != m["inst"]:
                    continue
                px, py = self.pin_xy(m, pin)
                s = side_of(r, px, py)
                tx = ty = 0.0
                c = 0
                if n["centroid"]:
                    tx, ty, c = n["centroid"][0] * n["n"], n["centroid"][1] * n["n"], n["n"]
                for i2, p2 in n["pins"]:
                    if (i2, p2) != (inst, pin):
                        qx, qy = self.pin_xy(pos[i2], p2)
                        tx, ty, c = tx + qx, ty + qy, c + 1
                e = out.setdefault(s, {"pins": 0, "behind": 0, "detour": 0.0, "tx": 0.0, "ty": 0.0, "nt": 0})
                e["pins"] += 1
                if c:
                    d = self._detour(r, px, py, tx / c, ty / c)
                    e["tx"] += tx / c
                    e["ty"] += ty / c
                    e["nt"] += 1
                    if d > 0:
                        e["behind"] += 1
                        e["detour"] += d
        for e in out.values():
            if e["nt"]:
                e["toward"] = [round(e["tx"] / e["nt"], 1), round(e["ty"] / e["nt"], 1)]
            for k in ("tx", "ty", "nt"):
                e.pop(k)
            e["detour"] = round(e["detour"], 1)
        return out

    def net_centroid(self, m):
        """Centroid of everything the macro's signal nets connect to"""
        sx = sy = 0.0
        c = 0
        for k in self.by_macro.get(m["inst"], []):
            n = self.nets[k]
            if n["centroid"]:
                sx += n["centroid"][0] * n["n"]
                sy += n["centroid"][1] * n["n"]
                c += n["n"]
        return (sx / c, sy / c) if c else None


def where(x, y, macros, run, cong=None):
    """A place in words: the macro it is at, else the block whose cells
    are densest there"""
    best, bd = None, math.inf
    for m in macros:
        r = rect(m)
        dx = max(r[0] - x, 0, x - r[2])
        dy = max(r[1] - y, 0, y - r[3])
        d = math.hypot(dx, dy)
        if d < bd:
            best, bd = m, d
    lab = best.get("label") or label(best["inst"], best.get("owner")) if best else None
    if best and bd <= NEAR:
        r = rect(best)
        if bd == 0:
            pos = "over"
        else:
            cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            w, h = r[2] - r[0], r[3] - r[1]
            pos = ("left of" if x < r[0] else "right of" if x > r[2] else "below" if y < r[1] else "above")
            if r[0] <= x <= r[2] or r[1] <= y <= r[3]:
                pass
            elif abs(x - cx) / w > abs(y - cy) / h:
                pos = "left of" if x < cx else "right of"
            else:
                pos = "below" if y < cy else "above"
        txt = f"{pos} {lab}" + (f" ({bd:.0f} um)" if bd > 0 else "")
    else:
        txt = None
    blk = None
    if run and run.get("groups"):
        b = run["bin"]
        key = (int(x // b), int(y // b))
        cnt = {}
        for g in run["groups"]:
            for ix, iy, n in g["bins"]:
                if abs(ix - key[0]) <= 1 and abs(iy - key[1]) <= 1:
                    cnt[g["name"]] = cnt.get(g["name"], 0) + n
        if cnt:
            blk = max(cnt, key=cnt.get)
    if blk and not blk.endswith("cells"):
        blk += " cells"
    if txt and blk:
        return f"{txt}, in {blk}"
    if txt:
        return txt
    if blk:
        return f"in {blk}" + (f", {bd:.0f} um from {lab}" if lab else "")
    return f"no cells nearby, {bd:.0f} um from {lab}" if lab else "no cells nearby"


def evaluate(fp, macros, run, vgrid, rd, model=None, base=None):
    """Per macro metrics and issues for a placement (macros: the floorplan's
    list with x/y/orient as placed now). base: the run's placement (inst ->
    [x, y, orient]) to report changes against"""
    model = model or Model(fp, run, rd)
    pos = {m["inst"]: m for m in macros}
    straps = run.get("straps") if run else None
    issues = check(fp, macros, straps, vgrid)
    out = []
    for i, m in enumerate(macros):
        e = {"inst": m["inst"], "label": m.get("label") or label(m["inst"], m.get("owner")),
             "owner": m.get("owner"), "movable": m["movable"], "x": m["x"], "y": m["y"], "orient": m["orient"],
             "issues": [t for _, t in issues[i]], "codes": [c for c, _ in issues[i]]}
        r = rect(m)
        cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        g = model.groups.get(m.get("owner"))
        if g and g.get("centroid"):
            e["owner_centroid"] = [round(v, 1) for v in g["centroid"]]
            e["owner_dist"] = round(math.hypot(cx - g["centroid"][0], cy - g["centroid"][1]), 1)
        if model.ok() and m["inst"] in model.by_macro:
            h, d = model.macro_cost(m, pos)
            e["nets"] = len(model.by_macro[m["inst"]])
            e["hpwl"] = round(h, 1)
            e["detour"] = round(d, 1)
            e["wl"] = round(h + d, 1)
            nc = model.net_centroid(m)
            if nc:
                e["net_centroid"] = [round(nc[0], 1), round(nc[1], 1)]
                e["net_dist"] = round(math.hypot(cx - nc[0], cy - nc[1]), 1)
            e["sides"] = model.pin_sides(m, pos)
            if base and m["inst"] in base:
                bx, by, bo = base[m["inst"]]
                bm = dict(m, x=bx, y=by, orient=bo)
                bh, bd = model.macro_cost(bm, dict(pos, **{m["inst"]: bm}))
                e["wl_run"] = round(bh + bd, 1)
        if rd and rd.cong and m["movable"]:
            hx, hy = fp["halo"]
            hole = (r[0] - hx, r[1] - hy, r[2] + hx, r[3] + hy)
            st = rd.cong.stats((hole[0] - RING, hole[1] - RING, hole[2] + RING, hole[3] + RING), hole)
            if st:
                e["ring"] = {"avg": round(st["avg"], 3), "saturated": round(st["sat"], 3),
                             "layers": {l: round(v, 2) for l, v in st["layers"].items()}}
        if m["movable"] and straps is not None:
            whole, cut = strap_overlap(m, straps, fp["pdn_halo"])
            e["straps_over"] = len(whole)
            e["straps_cut_by_halo"] = cut
        out.append(e)
    return out


def suggest(fp, macros, run, vgrid, rd, model=None, idx=None, coarse=40.0, fine=10.0, reach=240.0):
    """Per movable macro: the best orientation about its centre, then the
    best legal move within reach (a coarse grid, refined around its best),
    by wirelength (HPWL + detour), the cells held where the run put them"""
    model = model or Model(fp, run, rd)
    if not model.ok():
        return []
    straps = run.get("straps") if run else None
    pos = {m["inst"]: m for m in macros}
    base_issues = check(fp, macros, straps, vgrid)
    out = []
    for i, m in enumerate(macros):
        if not m["movable"] or (idx is not None and i not in idx) or m["inst"] not in model.by_macro:
            continue
        items = model.prepare(m, pos)
        h0, d0 = model.cost(items, m, m["x"], m["y"], m["orient"])
        wl0 = h0 + d0
        lab = m.get("label") or label(m["inst"], m.get("owner"))
        allowed = {c for c, _ in base_issues[i]}

        def legal(x, y, o):
            ms = list(macros)
            ms[i] = dict(m, x=x, y=y, orient=o)
            return all(c in allowed for c, _ in check(fp, ms, straps, vgrid, only={i})[i])

        r0 = rect(m)
        cx, cy = (r0[0] + r0[2]) / 2, (r0[1] + r0[3]) / 2
        cands = []
        for o in ("N", "S", "FN", "FS", "W", "E", "FW", "FE"):
            w, h = dims(m, o)
            x, y = (m["x"], m["y"]) if o == m["orient"] else (round(cx - w / 2), round(cy - h / 2))
            a, b = model.cost(items, m, x, y, o)
            cands.append((a + b, a, b, x, y, o))
        cands.sort()
        best_o = next((c for c in cands if legal(c[3], c[4], c[5])), None)
        s = {"inst": m["inst"], "label": lab, "wl": round(wl0, 1), "hpwl": round(h0, 1), "detour": round(d0, 1),
             "orients": {c[5]: round(c[0], 1) for c in cands}}
        if best_o and best_o[5] != m["orient"] and wl0 - best_o[0] > max(0.03 * wl0, 50):
            s["orient"] = {"to": best_o[5], "x": best_o[3], "y": best_o[4], "wl": round(best_o[0], 1),
                           "gain": round(wl0 - best_o[0], 1), "detour": round(best_o[2], 1)}
        o = s["orient"]["to"] if "orient" in s else m["orient"]
        bx, by = (s["orient"]["x"], s["orient"]["y"]) if "orient" in s else (m["x"], m["y"])
        ref = s["orient"]["wl"] if "orient" in s else wl0
        seen = {}

        def grid(x0, y0, st, n):
            for di in range(-n, n + 1):
                for dj in range(-n, n + 1):
                    x, y = x0 + di * st, y0 + dj * st
                    if (x, y) not in seen:
                        a, b = model.cost(items, m, x, y, o)
                        seen[(x, y)] = (a + b, a, b)
        grid(bx, by, coarse, int(reach / coarse))
        for _ in range(2):
            top = sorted(seen.items(), key=lambda kv: kv[1][0])[:3]
            for (x, y), _v in top:
                grid(x, y, fine, int(coarse / fine))
        moves = sorted(((v[0], abs(x - bx) + abs(y - by), x, y) for (x, y), v in seen.items()
                        if (x, y) != (bx, by)))
        for wl, _, x, y in moves[:300]:
            if ref - wl < max(0.03 * ref, 100):
                break
            if not legal(x, y, o):
                continue
            mv = {"x": x, "y": y, "orient": o, "dx": x - bx, "dy": y - by, "wl": round(wl, 1),
                  "gain": round(wl0 - wl, 1)}
            g = model.groups.get(m.get("owner"))
            if g and g.get("centroid"):
                w, h = dims(m, o)
                before = math.hypot(bx + w / 2 - g["centroid"][0], by + h / 2 - g["centroid"][1])
                after = math.hypot(x + w / 2 - g["centroid"][0], y + h / 2 - g["centroid"][1])
                mv["owner_dist"] = [round(before, 1), round(after, 1)]
            if rd and rd.cong:
                hx, hy = fp["halo"]
                rr = rect(m, x, y, o)
                hole = (rr[0] - hx, rr[1] - hy, rr[2] + hx, rr[3] + hy)
                st = rd.cong.stats((hole[0] - RING, hole[1] - RING, hole[2] + RING, hole[3] + RING), hole)
                if st:
                    mv["ring_avg"] = round(st["avg"], 3)
            s["move"] = mv
            break
        s["text"] = suggestion_text(s, m)
        out.append(s)
    return out


SIDE = {"L": "left", "R": "right", "B": "bottom", "T": "top"}


def suggestion_text(s, m):
    t = []
    if "orient" in s:
        o = s["orient"]
        t.append(f"orient {s['label']} {m['orient']} -> {o['to']} (about its centre, at [{o['x']:g}, {o['y']:g}]): "
                 f"WL {s['wl']:.0f} -> {o['wl']:.0f} um (-{o['gain']:.0f}), pin detour {s['detour']:.0f} -> "
                 f"{o['detour']:.0f} um")
    if "move" in s:
        mv = s["move"]
        dist = math.hypot(mv["dx"], mv["dy"])
        extra = ""
        if "owner_dist" in mv:
            a, b = mv["owner_dist"]
            extra = f", {'toward' if b < a else 'away from'} its block centroid ({a:.0f} -> {b:.0f} um)"
        if "ring_avg" in mv:
            extra += f", ring congestion there {mv['ring_avg'] * 100:.0f}% (last run)"
        t.append(f"move {s['label']} by ({mv['dx']:+g}, {mv['dy']:+g}) = {dist:.0f} um to [{mv['x']:g}, {mv['y']:g}] "
                 f"{mv['orient']}: WL -{mv['gain']:.0f} um total{extra}")
    return t

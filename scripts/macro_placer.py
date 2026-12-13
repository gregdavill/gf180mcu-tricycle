#!/usr/bin/env python3
"""Interactive macro placement (make macro-placer), routability report
(make macro-report) and pre-harden check (make macro-check).

Serves a page (scripts/macro_placer.html) that shows the die, the pad ring,
the macros of librelane/macros/macros_<MACROS>.yaml and, from a LibreLane
run, where each block's standard cells landed (heat map per block, with a
line from each macro to its block's centre), the core grid's Metal5 straps,
the global-routing congestion, detailed-routing / KLayout DRC / antenna
markers and the failing setup end points. Drag the SRAM/ROM macros, flip
them, check halos and strap coverage, then Save: the instances'
location/orientation lines in the YAML are rewritten in place (comments and
everything else kept). While a macro moves, the server re-evaluates the
placement (scripts/macro_placer_analysis.py, the same code as --report):
wirelength of the macros' signal nets with the cells held, pins facing away
from their cells, the hard rules. Congestion and markers stay the run's.

Usage: macro_placer.py [--macros FILE] [--slot FILE] [--run DIR] [--def FILE]
                       [--port N] [--no-browser]
       macro_placer.py --report [--run DIR] [--png OUT.png] [--layer Metal2]
                       [--json OUT.json] [--no-suggest]
       macro_placer.py --check [--run DIR]      (exit 1 on any hard-rule issue)
--run takes a run directory or a name under librelane/runs; by default the
run of the newest placed DEF (a step after global placement, a run in
progress included). Congestion, nets and pins come from the run's GRT ODB
through OpenROAD's Python (openroad on PATH: the nix shell), cached in
~/.cache/macro_placer.
"""

import argparse
import base64
import json
import os
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

import macro_placer_analysis as A

ROOT = Path(__file__).resolve().parent.parent
LIBRELANE = ROOT / "librelane"


def runs_dir():
    """librelane/runs; from a git worktree under .claude/worktrees (no runs
    of its own), the main checkout's; MACRO_PLACER_RUNS overrides"""
    if os.environ.get("MACRO_PLACER_RUNS"):
        return Path(os.environ["MACRO_PLACER_RUNS"])
    own = LIBRELANE / "runs"
    if own.is_dir() or ".claude" not in ROOT.parts:
        return own
    main = Path(*ROOT.parts[:ROOT.parts.index(".claude")])
    return main / "librelane/runs"


RUNS = runs_dir()
PAD_LEF = ROOT / "gf180mcu/gf180mcuD/libs.ref/gf180mcu_ocd_io/lef"

FIXED_PREFIX = ("gf180mcu_ws_ip__", "gf180mcu_gsd__")

PAD_GROUPS = [
    ("PSM1 (flash 2-7)", "#d62728", list(range(2, 10))),
    ("timer out", "#8c564b", list(range(10, 18))),
    ("timer in", "#bcbd22", list(range(18, 26))),
    ("PSM0 (PSRAM 30-35)", "#1f77b4", list(range(30, 46))),
    ("cJTAG", "#9467bd", [48, 49]),
    ("GPIO", "#7f7f7f", [0, 1, 26, 27, 28, 29, 46, 47]),
]

CELL_GROUPS = [
    ("PSM0", "#1f77b4", r"u_chip_core\.u_psm0\."),
    ("PSM1", "#d62728", r"u_chip_core\.u_psm1\."),
    ("core 0", "#2ca02c", r"u_chip_core\.gen_proc_wrapper\\\[0\\\]\."),
    ("core 1", "#17becf", r"u_chip_core\.gen_proc_wrapper\\\[1\\\]\."),
    ("core 2", "#98df8a", r"u_chip_core\.gen_proc_wrapper\\\[2\\\]\."),
    ("debug/JTAG", "#9467bd", r"u_chip_core\.(u_dbg_dm|u_dbg_dtm|u_jtag_tap|u_cjtag)\."),
    ("bus", "#ff7f0e", r"u_chip_core\.u_sbus_xbar\."),
    ("peripherals", "#8c564b", r"u_chip_core\.(u_gpioa|u_gpiob|g_timer0|u_sysctl|u_coremem|u_boot_rom|u_mailbox|u_uart|u_spi|u_i2c|u_dma)\."),
    ("GRAM", "#7b4173", r"u_chip_core\.u_gram\."),
    ("pad I/O cells", "#e377c2", r"u_chip_core\.gen_iob\\\["),
]
MACRO_OWNER = [
    ("PSM0", r"u_chip_core\.u_psm0\."),
    ("PSM1", r"u_chip_core\.u_psm1\."),
    ("core 0", r"u_chip_core\.gen_proc_wrapper\[0\]\."),
    ("core 1", r"u_chip_core\.gen_proc_wrapper\[1\]\."),
    ("core 2", r"u_chip_core\.gen_proc_wrapper\[2\]\."),
    ("GRAM", r"u_chip_core\.u_gram\."),
    ("peripherals", r"u_chip_core\.u_boot_rom\."),
]
BIN = 20.0


def dirpath(p, base):
    return (base / p[len("dir::"):]).resolve() if str(p).startswith("dir::") else Path(p)


def lef_macros(path):
    """{macro: {w, h, pins: [[x, y], ...], power: [[x0, y0, x1, y1, net], ...]}}
    from a LEF: signal pin rect centres, and the power pins' Metal3 rects"""
    out, cur, pin, layer = {}, None, None, None
    for line in Path(path).read_text().splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "MACRO":
            cur = t[1]
            out[cur] = {"w": 0.0, "h": 0.0, "pins": [], "power": []}
        elif cur and t[0] == "SIZE":
            out[cur]["w"], out[cur]["h"] = float(t[1]), float(t[3])
        elif cur and t[0] == "PIN":
            pin = t[1]
        elif cur and t[0] == "END" and len(t) > 1 and t[1] == pin:
            pin = None
        elif cur and pin and t[0] == "LAYER":
            layer = t[1]
        elif cur and pin in ("VDD", "VSS", "vdd", "vss") and t[0] == "RECT" and layer == "Metal3":
            x0, y0, x1, y1 = map(float, t[1:5])
            out[cur]["power"].append([x0, y0, x1, y1, pin.upper()])
        elif cur and pin and pin not in ("VDD", "VSS", "vdd", "vss") and t[0] == "RECT":
            x0, y0, x1, y1 = map(float, t[1:5])
            out[cur]["pins"].append([round((x0 + x1) / 2, 2), round((y0 + y1) / 2, 2)])
        elif cur and t[0] == "END" and len(t) > 1 and t[1] == cur:
            cur = None
    return out


def evaluate(v, die):
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v)
    if s.startswith("expr::"):
        s = s[len("expr::"):].replace("$DIE_AREA", "DIE_AREA")
        return float(eval(s, {"__builtins__": {}}, {"DIE_AREA": die}))
    return float(s)


def load_floorplan(macros_yaml, slot_yaml):
    slot = yaml.safe_load(Path(slot_yaml).read_text())
    die, core = [float(v) for v in slot["DIE_AREA"]], [float(v) for v in slot["CORE_AREA"]]
    cfg = yaml.safe_load((LIBRELANE / "config.yaml").read_text())
    halo = [float(cfg.get("FP_MACRO_HORIZONTAL_HALO", 0)), float(cfg.get("FP_MACRO_VERTICAL_HALO", 0))]
    pdn_halo = [float(cfg.get("FP_PDN_HORIZONTAL_HALO", 0)), float(cfg.get("FP_PDN_VERTICAL_HALO", 0))]
    m = yaml.safe_load(Path(macros_yaml).read_text())
    macros = []
    for cell, spec in m["MACROS"].items():
        lef = {}
        for p in spec.get("lef", []):
            lef.update(lef_macros(dirpath(p, LIBRELANE)))
        geom = lef.get(cell, {"w": 10.0, "h": 10.0, "pins": [], "power": []})
        for inst, pl in spec.get("instances", {}).items():
            loc = pl["location"]
            owner = next((o for o, rx in MACRO_OWNER if re.match(rx, inst)), None)
            macros.append({
                "inst": inst, "cell": cell, "w": geom["w"], "h": geom["h"], "pins": geom["pins"],
                "power": geom["power"],
                "x": evaluate(loc[0], die), "y": evaluate(loc[1], die),
                "orient": pl.get("orientation", "N"),
                "movable": not cell.startswith(FIXED_PREFIX), "owner": owner,
                "label": A.label(inst, owner),
            })
    iob = []
    iob_yaml = LIBRELANE / "iob_placement.yaml"
    if iob_yaml.exists():
        for name, pl in (yaml.safe_load(iob_yaml.read_text()) or {}).get(
                "MANUAL_GLOBAL_PLACEMENTS", {}).items():
            iob.append([float(pl["location"][0]), float(pl["location"][1])])
    return {"die": die, "core": core, "halo": halo, "pdn_halo": pdn_halo, "macros": macros, "iob": iob}


def load_run(def_path):
    """Pads, Metal5 straps, macro positions and cell heat map from a DEF"""
    text = Path(def_path).read_text()
    units = float(re.search(r"UNITS DISTANCE MICRONS (\d+)", text).group(1))
    pad_lef = {}
    for f in sorted(PAD_LEF.glob("*.lef")):
        pad_lef.update(lef_macros(f))
    comp = text[text.index("\nCOMPONENTS"):text.index("END COMPONENTS")]
    rx = re.compile(r"^\s*- (\S+) (\S+) \+ (?:PLACED|FIXED) \( (-?\d+) (-?\d+) \) (\S+)", re.M)
    grx = [(name, color, re.compile(r)) for name, color, r in CELL_GROUPS]
    bins = {name: {} for name, _, _ in CELL_GROUPS}
    sums = {name: [0.0, 0.0, 0] for name, _, _ in CELL_GROUPS}
    pads, run_macros, cells = [], {}, {}
    for name, cell, x, y, orient in rx.findall(comp):
        x, y = int(x) / units, int(y) / units
        cells[name.replace("\\", "")] = (x, y)
        if cell in pad_lef:
            g = pad_lef[cell]
            w, h = (g["w"], g["h"]) if orient in ("N", "S", "FN", "FS") else (g["h"], g["w"])
            m = re.match(r"bidir\\\[(\d+)\\\]\.pad", name)
            pads.append({"name": name.replace("\\", ""), "x": x, "y": y, "w": w, "h": h,
                         "idx": int(m.group(1)) if m else None})
            continue
        if cell.startswith(("R1W8T_", "ROM_")):
            run_macros[name.replace("\\", "")] = [x, y, orient]
            continue
        for gname, _, r in grx:
            if r.match(name):
                key = (int(x // BIN), int(y // BIN))
                b = bins[gname]
                b[key] = b.get(key, 0) + 1
                s = sums[gname]
                s[0] += x
                s[1] += y
                s[2] += 1
                break
    groups = []
    for gname, color, _ in CELL_GROUPS:
        s = sums[gname]
        groups.append({
            "name": gname, "color": color, "n": s[2],
            "centroid": [s[0] / s[2], s[1] / s[2]] if s[2] else None,
            "bins": [[k[0], k[1], v] for k, v in bins[gname].items()],
        })
    straps = []
    sn = text[text.index("\nSPECIALNETS"):text.index("END SPECIALNETS")]
    net = None
    for line in sn.splitlines():
        m = re.match(r"\s*- (\S+)", line)
        if m:
            net = m.group(1)
        m = re.search(r"Metal5 (\d+) \+ SHAPE STRIPE \( (-?\d+) (-?\d+) \) \( (-?\d+|\*) (-?\d+|\*) \)", line)
        if m and m.group(5) in ("*", m.group(3)):
            w = int(m.group(1)) / units
            x0, x1 = int(m.group(2)) / units, (int(m.group(4)) / units if m.group(4) != "*" else 0)
            straps.append({"net": net, "y": int(m.group(3)) / units, "w": w,
                           "x0": min(x0, x1), "x1": max(x0, x1)})
    rows = [int(x) for x in re.findall(r"^ROW \S+ \S+ (-?\d+) ", text, re.M)]
    return {"pads": pads, "groups": groups, "bin": BIN, "straps": straps, "macros": run_macros,
            "row_x0": min(rows) / units if rows else None,
            "def": run_label(def_path), "_cells": cells}


def core_vgrid(core_x0):
    """The core grid's vertical Metal4 straps as the next run builds them:
    PDN_VOFFSET / VPITCH / VWIDTH / VSPACING from the config (the offset,
    when not set, from the newest run's resolved config), from the core's
    left row edge. Their x positions hold wherever the macros are; the
    straps are cut at macro halos."""
    cfg = yaml.safe_load((LIBRELANE / "config.yaml").read_text())
    resolved = {}
    runs = sorted(RUNS.glob("*/resolved.json"), key=lambda p: p.stat().st_mtime)
    if runs:
        resolved = json.loads(runs[-1].read_text())
    get = lambda k, d: float(cfg.get(k, resolved.get(k, d)))
    return {"x0": core_x0, "offset": get("PDN_VOFFSET", 16.32), "pitch": get("PDN_VPITCH", 75),
            "width": get("PDN_VWIDTH", 15), "spacing": get("PDN_VSPACING", 1)}


def newest_def():
    """The most recently written placed DEF: a run step after the run's
    global placement (its DEF has the cells placed), or final/def"""
    cands = []
    for run in RUNS.glob("*"):
        steps = sorted(run.glob("[0-9]*-*"), key=lambda p: int(p.name.split("-")[0]))
        gpl = next((int(p.name.split("-")[0]) for p in steps if "globalplacement" in p.name), None)
        if gpl is None:
            continue
        cands += [p / "chip_top.def" for p in steps
                  if int(p.name.split("-")[0]) > gpl and (p / "chip_top.def").exists()]
    final = ROOT / "final/def/chip_top.def"
    if final.exists():
        cands.append(final)
    return max(cands, key=lambda p: p.stat().st_mtime, default=None)


def run_label(path):
    p = Path(path).resolve()
    try:
        rel = p.relative_to(RUNS.resolve())
        return f"{rel.parts[0]} / {rel.parts[1]}"
    except (ValueError, IndexError):
        pass
    try:
        rel = p.relative_to(ROOT)
    except ValueError:
        return str(p)
    parts = rel.parts
    if parts[:2] == ("librelane", "runs"):
        return f"{parts[2]} / {parts[3]}"
    return str(rel)


def save_yaml(path, placements):
    """Rewrite location/orientation of the given instances in place"""
    lines = Path(path).read_text().split("\n")
    done = set()
    for p in placements:
        key = re.compile(r"^(\s+)" + re.escape(p["inst"]) + r":\s*$")
        for i, line in enumerate(lines):
            m = key.match(line)
            if not m:
                continue
            ind = len(m.group(1))
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or
                                      len(lines[j]) - len(lines[j].lstrip()) > ind):
                s = lines[j].lstrip()
                pre = lines[j][:len(lines[j]) - len(s)]
                if s.startswith("location:"):
                    lines[j] = f"{pre}location: [{p['x']:g}, {p['y']:g}]"
                elif s.startswith("orientation:"):
                    lines[j] = f"{pre}orientation: {p['orient']}"
                j += 1
            done.add(p["inst"])
            break
    Path(path).write_text("\n".join(lines))
    return sorted(done)


def rel(p):
    p = Path(p).resolve()
    return os.path.relpath(p, ROOT) if p.is_relative_to(ROOT) else str(p)


def resolve_run(arg):
    """--run: a run directory, a run name under librelane/runs, or None (the
    run of the newest placed DEF)"""
    if arg:
        p = Path(arg)
        if not p.exists():
            p = RUNS / arg
        if not p.is_dir():
            raise SystemExit(f"no run directory {arg}")
        return p.resolve()
    d = newest_def()
    return A.run_of(d) if d else None


class Session:
    """A floorplan (the YAML) and a run's data, for report, check and page"""

    def __init__(self, macros_yaml, slot_yaml, run_dir=None, def_path=None, routability=True, log=print):
        self.macros_yaml, self.slot_yaml, self.log = macros_yaml, slot_yaml, log
        self.run_dir = run_dir
        self.def_path = Path(def_path) if def_path else None
        if self.def_path is None and run_dir:
            self.def_path = A.run_files(run_dir)["def"]
        if self.def_path is None and run_dir is None:
            self.def_path = newest_def()
            self.run_dir = A.run_of(self.def_path) if self.def_path else None
        self.run = {"error": "no DEF"}
        if self.def_path and self.def_path.exists():
            log(f"reading {self.def_path} ...")
            self.run = load_run(self.def_path)
            self.run["mtime"] = self.def_path.stat().st_mtime
        self.rd = A.RunData(self.run_dir, self.run.get("_cells"), log) if routability and self.run_dir else None
        self.fp = load_floorplan(macros_yaml, slot_yaml)
        self.vgrid = core_vgrid(self.run.get("row_x0") or self.fp["core"][0])
        self.model = A.Model(self.fp, self.run, self.rd)

    def straps(self):
        return self.run.get("straps")

    def macros_with(self, placements=None):
        ms = [dict(m) for m in self.fp["macros"]]
        if placements:
            by = {p["inst"]: p for p in placements}
            for m in ms:
                p = by.get(m["inst"])
                if p:
                    m.update(x=float(p["x"]), y=float(p["y"]), orient=p["orient"])
        return ms

    def evaluate(self, placements=None):
        ms = self.macros_with(placements)
        return A.evaluate(self.fp, ms, self.run, self.vgrid, self.rd, self.model, self.run.get("macros"))

    def where(self, x, y, macros=None):
        return A.where(x, y, macros or self.fp["macros"], self.run)

    def overlays(self):
        """Run data for the page and the PNG: congestion grid, markers,
        hot spots, timing end points"""
        out = {"sources": self.rd.sources() if self.rd else None}
        rd = self.rd
        if rd is None:
            return out
        c = rd.cong
        if c:
            def enc(vals):
                return base64.b64encode(bytes(255 if v < 0 else min(250, int(v * 200 + 0.5)) for v in vals)).decode()
            out["congestion"] = {"x0": c.xs[0], "y0": c.ys[0], "dx": c.xs[1] - c.xs[0], "dy": c.ys[1] - c.ys[0],
                                 "nx": c.nx, "ny": c.ny, "from_guide": c.from_guide,
                                 "layers": {l: enc(c.ratio[l]) for l in c.layers}, "total": enc(c.total),
                                 "summary": c.summary(), "ramp": A.RAMP, "blocked": A.BLOCKED}
            out["hotspots"] = c.hotspots(10, self.where)
            out["hotspots_by_layer"] = {l: c.hotspots(3, self.where, l) for l in c.layers}
        out["markers"] = [{"src": m["src"], "cat": m["cat"], "layer": m["layer"], "box": m["box"]}
                          for m in rd.markers[:20000]]
        if rd.drt:
            out["drt"] = rd.drt
        if rd.timing:
            t = rd.timing
            out["timing"] = {"corner": t["corner"], "source": t["source"],
                             "paths": [{"slack": p["slack"], "end": p["end"], "start": p["start"],
                                        "end_xy": p.get("end_xy"), "start_xy": p.get("start_xy")}
                                       for p in t["paths"][:200]]}
        return out


def region_counts(sess, markers):
    """Markers per source and place"""
    out = {}
    for m in markers:
        b = m["box"]
        w = sess.where((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        key = m["src"] + (f" {m['cat']}" if m["src"] == "DRT" else "") + (f" {m['layer']}" if m["layer"] else "")
        d = out.setdefault(key, {})
        d[w] = d.get(w, 0) + 1
    return {k: dict(sorted(v.items(), key=lambda kv: -kv[1])) for k, v in out.items()}


def timing_hotspots(sess, paths, bin_um=150.0, n=8):
    """Failing (or the worst 50) setup end points, clustered"""
    bad = [p for p in paths if p["slack"] < 0] or paths[:50]
    bins = {}
    for p in bad:
        xy = p.get("end_xy")
        if not xy:
            continue
        k = (int(xy[0] // bin_um), int(xy[1] // bin_um))
        b = bins.setdefault(k, {"n": 0, "worst": 0.0, "sx": 0.0, "sy": 0.0, "end": None})
        b["n"] += 1
        b["sx"] += xy[0]
        b["sy"] += xy[1]
        if b["end"] is None or p["slack"] < b["worst"]:
            b["worst"], b["end"] = p["slack"], p["end"]
    out = []
    for b in sorted(bins.values(), key=lambda b: (b["worst"], -b["n"]))[:n]:
        x, y = b["sx"] / b["n"], b["sy"] / b["n"]
        out.append({"x": round(x, 1), "y": round(y, 1), "endpoints": b["n"], "worst_slack": round(b["worst"], 3),
                    "worst_end": b["end"], "where": sess.where(x, y)})
    return out, len(bad), sum(1 for p in paths if p["slack"] < 0)


def build_report(sess, suggestions=True):
    ev = sess.evaluate()
    rep = {"run": sess.run_dir.name if sess.run_dir else None,
           "macros_file": rel(sess.macros_yaml),
           "sources": sess.rd.sources() if sess.rd else None}
    run_pos = sess.run.get("macros", {})
    rep["placement_vs_run"] = [
        {"label": m["label"], "yaml": [m["x"], m["y"], m["orient"]], "run": run_pos[m["inst"]]}
        for m in sess.fp["macros"]
        if m["inst"] in run_pos and (abs(run_pos[m["inst"]][0] - m["x"]) > 1e-3 or
                                     abs(run_pos[m["inst"]][1] - m["y"]) > 1e-3 or run_pos[m["inst"]][2] != m["orient"])]
    rep["checks"] = {"ok": not any(e["issues"] for e in ev),
                     "issues": [f"{e['label']}: {t}" for e in ev for t in e["issues"]]}
    rep["macros"] = [e for e in ev if e["movable"]]
    rd = sess.rd
    if rd and rd.cong:
        rep["congestion"] = {"source": rd.sources()["congestion"], "layers": rd.cong.summary(),
                             "hotspots": rd.cong.hotspots(10, sess.where),
                             "by_layer": {l: rd.cong.hotspots(3, sess.where, l) for l in rd.cong.layers}}
    if rd:
        drt_markers = [m for m in rd.markers if m["src"] == "DRT"]
        rep["detailed_routing"] = {"log": rd.drt, "markers": len(drt_markers),
                                   "by_region": region_counts(sess, drt_markers)}
        other = [m for m in rd.markers if m["src"] != "DRT"]
        rep["drc"] = {"counts": {f"{s} {c}": n for (s, c), n in sorted(rd.drc_counts.items()) if s != "DRT"},
                      "by_region": region_counts(sess, other)}
        if rd.timing:
            hs, nbad, nfail = timing_hotspots(sess, rd.timing["paths"])
            rep["timing"] = {"corner": rd.timing["corner"], "source": rd.timing["source"],
                             "worst_slack": rd.timing["paths"][0]["slack"], "failing_endpoints_listed": nfail,
                             "hotspots": hs}
    if suggestions:
        rep["suggestions"] = A.suggest(sess.fp, sess.fp["macros"], sess.run, sess.vgrid, sess.rd, sess.model)
    return rep


def pct(v):
    return "-" if v is None else f"{v * 100:.0f}%"


def report_text(rep):
    L = []
    src = rep.get("sources") or {}
    L.append(f"# Macro placement report: {rep['macros_file']} against {rep['run']}")
    L.append("sources: " + ", ".join(f"{k} {v}" for k, v in src.items() if v and k != "run"))
    if rep["placement_vs_run"]:
        L.append("YAML differs from the run for: " + "; ".join(
            f"{d['label']} {d['run'][0]:g},{d['run'][1]:g} {d['run'][2]} -> {d['yaml'][0]:g},{d['yaml'][1]:g} "
            f"{d['yaml'][2]}" for d in rep["placement_vs_run"]) + " (cells, congestion and DRC are the run's)")
    L.append("")
    L.append("## Hard checks: " + ("PASS" if rep["checks"]["ok"] else f"FAIL ({len(rep['checks']['issues'])})"))
    L += [f"- {t}" for t in rep["checks"]["issues"]]
    L.append("")
    L.append("## Macros")
    L.append(f"{'macro':<16} {'at':>15} {'or':>2} {'owner':<8} {'d_own':>6} {'d_net':>6} {'nets':>4} "
             f"{'HPWL':>7} {'detour':>6} {'ring':>4} {'sat':>4}  pins behind (side: n/pins)")
    for e in rep["macros"]:
        ring = e.get("ring")
        sides = e.get("sides", {})
        beh = " ".join(f"{A.SIDE[k][0].upper()}:{v['behind']}/{v['pins']}" for k, v in sorted(sides.items()))
        L.append(f"{e['label']:<16} {e['x']:>7g},{e['y']:<7g} {e['orient']:>2} {str(e.get('owner') or '-'):<8} "
                 f"{e.get('owner_dist', float('nan')):>6.0f} {e.get('net_dist', float('nan')):>6.0f} "
                 f"{e.get('nets', 0):>4} {e.get('hpwl', 0):>7.0f} {e.get('detour', 0):>6.0f} "
                 f"{pct(ring['avg']) if ring else '-':>4} {pct(ring['saturated']) if ring else '-':>4}  {beh}")
    L.append("d_own: macro centre to its block's cell centroid; d_net: to the centroid of the cells its nets reach "
             "(um). HPWL: of its signal nets (other pins held); detour: extra length for pins whose net lies "
             f"behind their edge. ring: GRT usage (all layers) within {A.RING:g} um of the halo; sat: share of "
             "those gcells with a layer >= 90%.")
    wrong = []
    for e in rep["macros"]:
        for k, v in e.get("sides", {}).items():
            if v["behind"] and v["detour"] > 0:
                tw = v.get("toward")
                wrong.append(f"- {e['label']}: {v['behind']} of {v['pins']} {A.SIDE[k]}-edge pins face away from "
                             f"their cells (towards {tw[0]:.0f},{tw[1]:.0f}), detour {v['detour']:.0f} um")
    if wrong:
        L.append("")
        L.append("## Pins facing away from their cells")
        L += wrong
    halo = [f"- {e['label']}: {e['straps_over']} whole Metal5 straps over it; halo cuts {', '.join(e['straps_cut_by_halo'])}"
            for e in rep["macros"] if e.get("straps_cut_by_halo")]
    if halo:
        L.append("")
        L.append("## Metal5 straps cut by a macro's PDN halo (whole straps over the macro are fine)")
        L += halo
    c = rep.get("congestion")
    if c:
        L.append("")
        L.append(f"## Global-routing congestion ({c['source']})")
        L.append("  " + "  ".join(f"{l}: {pct(v['usage'])} used, {v['gcells_over_90pct']} gcells >=90%, "
                                  f"{v['gcells_overflow']} overflow" for l, v in c["layers"].items()))
        L.append("Hot spots (#n as on the PNG; all-layer usage, 3x3 gcells, and per layer):")
        for n, h in enumerate(c["hotspots"], 1):
            lay = ", ".join(f"{l[-1]}:{pct(v)}" for l, v in h["layers"].items())
            L.append(f"  #{n} ({h['x']:.0f}, {h['y']:.0f}) {pct(h['ratio'])} [M{lay.replace(', ', ' M')}] - {h['where']}")
        for l, hs in c["by_layer"].items():
            L.append(f"  {l} peaks: " + "; ".join(f"({h['x']:.0f}, {h['y']:.0f}) {pct(h['ratio'])} {h['where']}"
                                                for h in hs))
    d = rep.get("detailed_routing")
    if d:
        L.append("")
        log = d.get("log") or {}
        L.append(f"## Detailed routing: {d['markers']} markers in the .drc"
                 + (f"; log: {log.get('violations')} violations after iteration {log.get('iteration')}"
                    + ("" if log.get("done") else " (still running" + (f", {log['progress']}" if log.get("progress")
                                                                    else "") + ")") if log else ""))
        L += [f"  {t}" for t in A.drt_story(log)] if log else []
        if log.get("table"):
            for typ, per in log["table"].items():
                L.append(f"  now {typ}: " + ", ".join(f"{k} {v}" for k, v in per.items()))
        if log and not d["markers"]:
            L.append("  (no marker locations: the router writes them only at the end, for what is left"
                     + ("; the shorts above were transient" if log.get("violations") == 0 else "")
                     + ". The GRT layer peaks above show where a layer runs short of tracks.)")
        for k, regions in d["by_region"].items():
            L.append(f"  {k}: " + "; ".join(f"{n} {w}" for w, n in list(regions.items())[:6]))
    dr = rep.get("drc")
    if dr and dr["counts"]:
        L.append("")
        L.append("## Sign-off DRC / antenna markers")
        L.append("  " + ", ".join(f"{k} {n}" for k, n in dr["counts"].items()))
        for k, regions in dr["by_region"].items():
            L.append(f"  {k}: " + "; ".join(f"{n} {w}" for w, n in list(regions.items())[:6]))
    t = rep.get("timing")
    if t:
        L.append("")
        L.append(f"## Setup timing ({t['source']} {t['corner']}): worst slack {t['worst_slack']:.3f} ns, "
                 f"{t['failing_endpoints_listed']} failing end points in the report")
        for h in t["hotspots"]:
            L.append(f"  ({h['x']:.0f}, {h['y']:.0f}) {h['endpoints']} end points, worst {h['worst_slack']:.3f} ns "
                     f"({h['worst_end']}) - {h['where']}")
    sg = rep.get("suggestions")
    if sg is not None:
        L.append("")
        L.append("## Suggestions (cells held where the run put them; re-run to confirm)")
        any_ = False
        for s in sg:
            for line in s["text"]:
                L.append(f"- {line}")
                any_ = True
        if not any_:
            L.append("- none: no orientation or legal move within 240 um cuts a macro's WL by >3%")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--macros", default=str(LIBRELANE / "macros/macros_3v3_r1w.yaml"))
    ap.add_argument("--slot", default=str(LIBRELANE / "slots/slot_1x0p5.yaml"))
    ap.add_argument("--run", default=None,
                    help="run directory or name under librelane/runs (default: the run of the newest placed DEF)")
    ap.add_argument("--def", dest="def_path", default=None,
                    help="cells from this DEF (default: the run's newest placed DEF, followed)")
    ap.add_argument("--report", action="store_true", help="write the routability report (no server)")
    ap.add_argument("--png", default=None, help="with --report: write the floorplan image here")
    ap.add_argument("--layer", default=None,
                    help="with --png: congestion of this routing layer (e.g. Metal2), not all layers")
    ap.add_argument("--json", default=None, help="with --report: write the report as JSON here")
    ap.add_argument("--no-suggest", action="store_true", help="with --report: skip the move search")
    ap.add_argument("--check", action="store_true",
                    help="check the YAML's placement against the hard rules; exit 1 on any issue")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    log = lambda *x: print(*x, file=sys.stderr)

    if a.check:
        run = resolve_run(a.run)
        sess = Session(a.macros, a.slot, run, a.def_path, routability=False, log=log)
        ev = sess.evaluate()
        bad = [f"{e['label']}: {t}" for e in ev for t in e["issues"]]
        if sess.straps() is None:
            print("warning: no run DEF, Metal5 strap rules not checked", file=sys.stderr)
        for t in bad:
            print(f"FAIL {t}")
        print(f"{'FAIL' if bad else 'PASS'}: {len(bad)} issue(s) in {rel(a.macros)}"
              + (f" (straps from {sess.run.get('def')})" if sess.straps() is not None else ""))
        sys.exit(1 if bad else 0)

    if a.report:
        run = resolve_run(a.run)
        if run is None:
            raise SystemExit("no run found: give --run")
        sess = Session(a.macros, a.slot, run, a.def_path, log=log)
        rep = build_report(sess, suggestions=not a.no_suggest)
        if a.json:
            Path(a.json).write_text(json.dumps(rep, indent=1, default=str))
            log(f"wrote {a.json}")
        if a.png:
            import macro_placer_png
            macro_placer_png.render(a.png, sess, rep, a.layer)
            log(f"wrote {a.png}")
        sys.stdout.write(report_text(rep))
        sys.exit(0)

    state = {"key": None, "sess": None, "overlays": None}
    lock = threading.Lock()

    def session():
        with lock:
            run = resolve_run(a.run)
            d = Path(a.def_path) if a.def_path else (A.run_files(run)["def"] if run else None)
            key = (str(run), str(d), d.stat().st_mtime if d and d.exists() else None)
            if key != state["key"]:
                state["sess"] = Session(a.macros, a.slot, run, d, log=log)
                state["overlays"] = None
                state["key"] = key
            else:
                state["sess"].fp = load_floorplan(a.macros, a.slot)
            return state["sess"]

    session()
    page = (Path(__file__).parent / "macro_placer.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def json(self, obj):
            self.send(200, json.dumps(obj, default=str).encode(), "application/json")

        def do_GET(self):
            if self.path == "/":
                self.send(200, page, "text/html; charset=utf-8")
            elif self.path == "/api/state":
                sess = session()
                st = dict(sess.fp)
                st["vgrid"] = sess.vgrid
                run = {k: v for k, v in sess.run.items() if not k.startswith("_")}
                st.update({"run": run, "pad_groups": [
                    {"name": n, "color": c, "pads": p} for n, c, p in PAD_GROUPS],
                    "macros_file": rel(a.macros)})
                self.json(st)
            elif self.path == "/api/overlays":
                sess = session()
                if state["overlays"] is None:
                    state["overlays"] = sess.overlays()
                self.json(state["overlays"])
            else:
                self.send(404, b"", "text/plain")

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
            if self.path == "/api/save":
                done = save_yaml(a.macros, body["placements"])
                print(f"saved {len(done)} placements to {a.macros}")
                return self.json({"saved": done})
            sess = state["sess"]
            if self.path == "/api/eval":
                return self.json({"macros": sess.evaluate(body.get("placements"))})
            if self.path == "/api/suggest":
                ms = sess.macros_with(body.get("placements"))
                idx = {i for i, m in enumerate(ms) if m["inst"] == body.get("inst")} or None
                return self.json({"suggestions": A.suggest(sess.fp, ms, sess.run, sess.vgrid, sess.rd,
                                                           sess.model, idx)})
            self.send(404, b"", "text/plain")

    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"macro placer at {url} (Ctrl-C to stop)")
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

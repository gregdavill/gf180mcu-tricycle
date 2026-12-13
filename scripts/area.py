#!/usr/bin/env python3
"""Standard cell area per top-level block of chip_core.

Reads the hierarchical netlist LibreLane's Yosys.Synthesis writes
before it flattens (SYNTH_HIERARCHY_MODE deferred_flatten:
<step>/chip_top.nl.v.hierarchy.nl.v) and the cell areas from the
standard cell Liberty. Yosys names every module after its instance path
(gpio$chip_top.u_chip_core.u_gpioa), so each module's own cells are
charged to the first instance below u_chip_core. Macros (SRAM, ROM,
pads, logos) are counted, not sized: this is the synthesis cell area
before placement, so no fill, tap, buffering or CTS cells.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict

CORE = "chip_top.u_chip_core"


def liberty_areas(path):
    areas = {}
    cell = None
    with open(path) as f:
        for line in f:
            m = re.match(r'\s*cell\s*\(\s*"?([^")\s]+)"?\s*\)', line)
            if m:
                cell = m.group(1)
                continue
            m = re.match(r"\s*area\s*:\s*([0-9.eE+-]+)", line)
            if m and cell and cell not in areas:
                areas[cell] = float(m.group(1))
    return areas


def parse_netlist(path):
    """{module: Counter(cell type)} for every module in a Yosys netlist."""
    mods = {}
    cur = None
    inst = re.compile(r"^\s+(\\\S+|[A-Za-z_]\w*)\s+(\\\S+|[A-Za-z_]\w*)\s*\($")
    with open(path) as f:
        for line in f:
            if line.startswith("module "):
                cur = line.split()[1].split("(")[0].lstrip("\\")
                mods[cur] = Counter()
            elif line.startswith("endmodule"):
                cur = None
            elif cur is not None:
                m = inst.match(line)
                if m:
                    mods[cur][m.group(1).lstrip("\\")] += 1
    return mods


def block_of(module):
    """The block a module's own cells are charged to: the first instance
    below u_chip_core (generate scopes like gen_proc_wrapper[1] kept)."""
    path = module.split("$", 1)[1] if "$" in module else module
    if path == "chip_top":
        return "chip_top (pads, ties)"
    if path == CORE:
        return "chip_core (glue)"
    if path.startswith(CORE + "."):
        rest = path[len(CORE) + 1:]
        parts = rest.split(".")
        first = parts[0]
        if (first.startswith("gen_") or first.startswith("g_")) and len(parts) > 1:
            first = parts[0] + "." + parts[1]
        return first
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("netlist", help="chip_top.nl.v.hierarchy.nl.v")
    ap.add_argument("liberty", help="standard cell Liberty (area source)")
    ap.add_argument("--json", help="write the table as JSON here")
    ap.add_argument("--per-instance", dest="group", action="store_false",
                    help="one row per instance instead of summing repeated "
                         "blocks (gen_iob[*], gen_proc_wrapper[*], ...)")
    args = ap.parse_args()

    areas = liberty_areas(args.liberty)
    mods = parse_netlist(args.netlist)

    blocks = defaultdict(lambda: {"area": 0.0, "cells": 0, "seq_area": 0.0, "macros": Counter()})
    unknown = Counter()
    for mod, cells in mods.items():
        b = blocks[block_of(mod)]
        for typ, n in cells.items():
            if typ in mods:
                continue
            if typ in areas:
                b["area"] += areas[typ] * n
                b["cells"] += n
                if re.search(r"__(df|sdf|dlx|icg|latq)", typ):
                    b["seq_area"] += areas[typ] * n
            else:
                b["macros"][typ] += n
                unknown[typ] += n

    if args.group:
        grouped = defaultdict(lambda: {"area": 0.0, "cells": 0, "seq_area": 0.0, "macros": Counter(), "n": 0})
        for name, b in blocks.items():
            g = re.sub(r"\[\d+\]", "[*]", name)
            gb = grouped[g]
            gb["area"] += b["area"]
            gb["cells"] += b["cells"]
            gb["seq_area"] += b["seq_area"]
            gb["macros"].update(b["macros"])
            gb["n"] += 1
        blocks = grouped

    total = sum(b["area"] for b in blocks.values())
    rows = sorted(blocks.items(), key=lambda kv: -kv[1]["area"])
    w = max(len(k) + (5 if args.group else 0) for k, _ in rows)
    print(f"{'block':<{w}} {'area um2':>11} {'%':>6} {'cells':>7} {'seq %':>6}  macros")
    for name, b in rows:
        label = name + (f" (x{b['n']})" if args.group and b["n"] > 1 else "")
        macros = ", ".join(f"{t} x{n}" if n > 1 else t for t, n in sorted(b["macros"].items()))
        seq = 100 * b["seq_area"] / b["area"] if b["area"] else 0
        print(f"{label:<{w}} {b['area']:>11.0f} {100 * b['area'] / total:>6.1f} {b['cells']:>7} {seq:>6.0f}  {macros}")
    print(f"{'total':<{w}} {total:>11.0f} {100.0:>6.1f} {sum(b['cells'] for b in blocks.values()):>7}")
    print(f"\n{total / 1e6:.3f} mm2 of standard cells at synthesis (no fill/tap/CTS/repair buffers)")

    if args.json:
        with open(args.json, "w") as f:
            json.dump({k: {"area_um2": round(v["area"], 1), "cells": v["cells"],
                           "seq_area_um2": round(v["seq_area"], 1),
                           "macros": dict(v["macros"])} for k, v in rows}, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())

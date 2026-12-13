"""Dump what the macro placer needs from a LibreLane ODB, as JSON.

Run by scripts/macro_placer.py under OpenROAD's Python:
    openroad -python -exit scripts/macro_placer_odb.py IN.odb OUT.json

Writes:
  dbu, die                 database units per um, die box (um)
  gcell                    global-routing grid: x/y boundaries (um) and,
                           per routing layer, capacity and usage per gcell
                           (row-major, index j * nx + i) as left by the
                           global router (usage counts blockages too)
  layers                   routing layers: name, direction
  macros                   per block instance (SRAM/ROM/IDs): master, origin
                           (um), DEF orientation, size, signal pins (master
                           coordinates: bbox, um)
  nets                     every signal net with a macro pin on it: the
                           macro pins, and the other pins' bbox, centroid
                           and count (cell pins, top-level ports)
"""

import json
import sys

import odb

ORIENT = {"R0": "N", "R90": "W", "R180": "S", "R270": "E",
          "MY": "FN", "MX": "FS", "MXR90": "FW", "MYR90": "FE"}


def main(src, dst):
    db = odb.dbDatabase.create()
    odb.read_db(db, src)
    blk = db.getChip().getBlock()
    tech = db.getTech()
    dbu = float(blk.getDbUnitsPerMicron())
    um = lambda v: round(v / dbu, 4)
    die = blk.getDieArea()
    out = {"dbu": dbu, "die": [um(die.xMin()), um(die.yMin()), um(die.xMax()), um(die.yMax())],
           "layers": [], "gcell": None, "macros": {}, "nets": []}

    layers = [l for l in tech.getLayers() if l.getRoutingLevel() > 0]
    for l in layers:
        out["layers"].append({"name": l.getName(), "dir": str(l.getDirection())})

    g = blk.getGCellGrid()
    if g is not None:
        xs, ys = list(g.getGridX()), list(g.getGridY())
        gc = {"xs": [um(v) for v in xs] + [um(die.xMax())],
              "ys": [um(v) for v in ys] + [um(die.yMax())], "layers": {}}
        nx, ny = len(xs), len(ys)
        for l in layers:
            cap, use = [0] * (nx * ny), [0] * (nx * ny)
            for j in range(ny):
                for i in range(nx):
                    cap[j * nx + i] = int(g.getCapacity(l, i, j))
                    use[j * nx + i] = int(g.getUsage(l, i, j))
            if any(cap):
                gc["layers"][l.getName()] = {"cap": cap, "use": use}
        out["gcell"] = gc

    macro_insts = set()
    for inst in blk.getInsts():
        m = inst.getMaster()
        if not m.isBlock():
            continue
        name = inst.getName().replace("\\", "")
        macro_insts.add(inst.getName())
        x, y = inst.getLocation()
        bb = inst.getBBox()
        pins = {}
        for mt in m.getMTerms():
            if mt.getSigType() in ("POWER", "GROUND"):
                continue
            b = mt.getBBox()
            pins[mt.getName()] = [um(b.xMin()), um(b.yMin()), um(b.xMax()), um(b.yMax())]
        out["macros"][name] = {
            "master": m.getName(), "orient": ORIENT.get(inst.getOrient(), inst.getOrient()),
            "x": um(bb.xMin()), "y": um(bb.yMin()), "w": um(m.getWidth()), "h": um(m.getHeight()),
            "pins": pins,
        }

    seen = set()
    for inst in blk.getInsts():
        if inst.getName() not in macro_insts:
            continue
        for it in inst.getITerms():
            net = it.getNet()
            if net is None or net.getSigType() in ("POWER", "GROUND") or net.getName() in seen:
                continue
            seen.add(net.getName())
            mpins, pts = [], []
            for o in net.getITerms():
                oi = o.getInst()
                if oi.getName() in macro_insts:
                    mpins.append([oi.getName().replace("\\", ""), o.getMTerm().getName()])
                    continue
                ok, ox, oy = o.getAvgXY()
                if not ok:
                    b = oi.getBBox()
                    ox, oy = (b.xMin() + b.xMax()) // 2, (b.yMin() + b.yMax()) // 2
                pts.append((ox, oy))
            for bt in net.getBTerms():
                for bp in bt.getBPins():
                    b = bp.getBBox()
                    pts.append(((b.xMin() + b.xMax()) // 2, (b.yMin() + b.yMax()) // 2))
            rec = {"net": net.getName().replace("\\", ""), "sig": str(net.getSigType()),
                   "macro_pins": mpins, "n": len(pts)}
            if pts:
                xs_, ys_ = [p[0] for p in pts], [p[1] for p in pts]
                rec["bbox"] = [um(min(xs_)), um(min(ys_)), um(max(xs_)), um(max(ys_))]
                rec["centroid"] = [um(sum(xs_) / len(pts)), um(sum(ys_) / len(pts))]
            out["nets"].append(rec)

    with open(dst, "w") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

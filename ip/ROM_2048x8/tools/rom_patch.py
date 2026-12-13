#!/usr/bin/env python3
"""Program a GF180MCU via1 NOR mask ROM macro with new contents (via patch).

The ROM stores a bit as the presence (0) or absence (1) of one Via1 per bit cell (the
"programming via"); every other layer is the same for any contents. The macro is delivered as a
base layout without programming vias (all words 0xff..f), and this tool adds the vias for an
image. The replica columns of the self-timed capture (blocks without the output register) are
always programmed and part of the base layout and netlist: their cells (ReplicaBitPair) are not
bit pair cells of the array, so this tool neither adds nor removes their vias:

    python rom_patch.py ROM_64x8_patch.json image.hex [--out DIR] [--name STEM] [--check]

Inputs: the patch template of the macro (<stem>_patch.json, written by make_rom.py next to this
tool), the base GDS and base SPICE netlist it names (looked up next to the template, in ../gds and
../spice of a package, or given with --base-gds/--base-spi), and a hex file: one word per line,
lowest address first, `//` comments allowed, fewer lines than words pad with 0.

Outputs in DIR (default .), STEM default = the macro name:
  STEM_prog.gds   the programming Via1 shapes only (layer 35/0), flat, in macro coordinates
  STEM.gds        the programmed macro: base GDS with the bit pair cells swapped for the
                  programmed variants (the same cells, hierarchy and geometry as the generator's
                  own GDS for this image)
  STEM.spi        the matching LVS netlist (the netlist depends on the contents)
  STEM.hex        the image normalised to one word per line, all words (for $readmemh)
--check only checks that the hex file fits the macro (word count, word width).

Depends on the KLayout Python module (pip install klayout) only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

VARIANTS = ("NN", "PN", "NP", "PP")   # P: row 0 / row 1 of the pair programmed (reads 0)


# ---------------------------------------------------------------------------- image
def read_hex(path: Path, words: int, bits: int) -> list[int]:
    """Words of a hex image; raises ValueError when it does not fit the macro."""
    vals = []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        t = line.split("//")[0].strip()
        if not t:
            continue
        if not re.fullmatch(r"[0-9a-fA-F_]+", t):
            raise ValueError(f"{path}:{n}: not a hex word: {t!r} (one word per line, no @address)")
        vals.append(int(t.replace("_", ""), 16))
    if len(vals) > words:
        raise ValueError(f"{path}: {len(vals)} words, the macro has {words}")
    bad = [i for i, v in enumerate(vals) if v >> bits]
    if bad:
        raise ValueError(f"{path}: word {bad[0]} = {vals[bad[0]]:#x} is wider than {bits} bits"
                         + (f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""))
    return vals + [0]*(words - len(vals))


def array_bits(image: list[int], bits: int, colmux: int) -> list[list[int]]:
    """[row][column] of the array: word a in row a // colmux, column bit*colmux + a % colmux"""
    rows = len(image)//colmux
    res = [[1]*(bits*colmux) for _ in range(rows)]
    for a, w in enumerate(image):
        for b in range(bits):
            res[a//colmux][b*colmux + a % colmux] = (w >> b) & 1
    return res


def pair_variant(bitsrc, k: int, c: int) -> str:
    return "".join("P" if bitsrc[2*k + i][c] == 0 else "N" for i in (0, 1))


# ---------------------------------------------------------------------------- GDS
def _pairs(ly, arr, nn_ci, W: int):
    """[(pair row k, column c, trans, instance)] of the bit pair instances in the array cell:
    even columns unmirrored at x0 + c*W, odd columns mirrored at x0 + (c + 1)*W."""
    insts = [i for i in arr.each_inst() if i.cell_index == nn_ci]
    x0 = min(i.trans.disp.x for i in insts if not i.trans.is_mirror())
    ys = sorted({i.trans.disp.y for i in insts})
    out = []
    for i in insts:
        d = i.trans.disp
        c = (d.x - x0)//W - (1 if i.trans.is_mirror() else 0)
        out.append((ys.index(d.y), c, i.trans, i))
    return sorted(out, key=lambda x: x[:2])


def patch_gds(tpl: dict, base_gds: Path, bitsrc, out_gds: Path, prog_gds: Path) -> int:
    import klayout.db as db
    ly = db.Layout()
    ly.read(str(base_gds))
    layer = ly.layer(db.LayerInfo(*tpl["via_layer"]))
    nn = ly.cell(tpl["pair_cell"])
    arr = ly.cell(tpl["array_cell"])
    top = ly.cell(tpl["name"])
    pairs = _pairs(ly, arr, nn.cell_index(), tpl["col_pitch_dbu"])
    if len(pairs) != tpl["rows"]//2*tpl["cols"]:
        raise SystemExit(f"{base_gds}: {len(pairs)} bit pair instances, expected {tpl['rows']//2*tpl['cols']}")
    ref = db.Layout()   # the base vias from a separate copy (a Region on a layout is evaluated lazily)
    ref.read(str(base_gds))
    base_v = db.Region(ref.cell(tpl["name"]).begin_shapes_rec(ref.layer(db.LayerInfo(*tpl["via_layer"]))))
    cells = {"NN": nn}
    if sorted((k, c) for k, c, _, _ in pairs) != [(k, c) for k in range(tpl["rows"]//2) for c in range(tpl["cols"])]:
        raise SystemExit(f"{base_gds}: bit pair placement does not match the template")
    swap = []
    for k, c, trans, inst in pairs:
        v = pair_variant(bitsrc, k, c)
        if v not in cells:
            cell = ly.create_cell(f"BitPair_{v}")
            cell.copy_shapes(nn)
            cell.copy_instances(nn)
            for i in (0, 1):
                if v[i] == "P":
                    cell.shapes(layer).insert(db.Box(*tpl["pair_vias"][i]))
            cells[v] = cell
        if v != "NN":
            swap.append((inst, trans, cells[v].cell_index()))
    for inst, trans, ci in swap:
        inst.delete()
        arr.insert(db.CellInstArray(ci, trans))
    if not any(i.cell_index == nn.cell_index() for i in arr.each_inst()):
        ly.delete_cell(nn.cell_index())
    ly.write(str(out_gds))
    prog = db.Region(top.begin_shapes_rec(layer)) - base_v
    pl = db.Layout()
    pl.dbu = ly.dbu
    pc = pl.create_cell(out_gds.stem + "_prog")
    pc.shapes(pl.layer(db.LayerInfo(*tpl["via_layer"]))).insert(prog)
    pl.write(str(prog_gds))
    return prog.count()


# ---------------------------------------------------------------------------- SPICE
def patch_spi(tpl: dict, base_spi: Path, bitsrc) -> str:
    text = Path(base_spi).read_text()
    blk = re.compile(r"^\.subckt BitPair_NN .*?^\.ends BitPair_NN\n\n", re.M | re.S)
    if len(blk.findall(text)) != 1:
        raise SystemExit(f"{base_spi}: not a base netlist (one BitPair_NN subcircuit expected)")
    order = []
    lines = text.split("\n")
    pat = re.compile(r"^(Xp(\d+)x(\d+) .*) BitPair_NN$")
    for n, line in enumerate(lines):
        m = pat.match(line)
        if m:
            v = pair_variant(bitsrc, int(m.group(2)), int(m.group(3)))
            if v not in order:
                order.append(v)
            lines[n] = f"{m.group(1)} BitPair_{v}"
    defs = "".join(tpl["pair_subckts"][v] + "\n" for v in order)
    return blk.sub(lambda _: defs, "\n".join(lines), count=1)


# ---------------------------------------------------------------------------- template
def build_template(name: str, words: int, bits: int, colmux: int, base_gds: Path, base_spi: Path,
                   calib_gds: Path, calib_spi: Path) -> dict:
    """Patch template from the base (no programming via) and the calibration (every bit pair
    variant, see calib_image) outputs of the generator."""
    import klayout.db as db
    ly = db.Layout()
    ly.read(str(calib_gds))
    layer = ly.layer(db.LayerInfo(35, 0))
    reg = lambda v: db.Region(ly.cell(f"BitPair_{v}").shapes(layer))
    vias = []
    for v in ("PN", "NP"):
        d = reg(v) - reg("NN")
        if d.count() != 1:
            raise SystemExit(f"{calib_gds}: BitPair_{v} has {d.count()} programming vias, expected 1")
        b = d.bbox()
        vias.append([b.left, b.bottom, b.right, b.top])
    if (reg("PP") - reg("NN")).count() != 2:
        raise SystemExit(f"{calib_gds}: BitPair_PP must have 2 programming vias")
    text = Path(calib_spi).read_text()
    subckts = {}
    for v in VARIANTS:
        m = re.search(rf"^\.subckt BitPair_{v} .*?^\.ends BitPair_{v}\n", text, re.M | re.S)
        subckts[v] = m.group(0)
    w = round(1.57/ly.dbu)
    nn = ly.cell("BitPair_NN")
    tpl = dict(name=name, words=words, bits=bits, colmux=colmux, rows=words//colmux, cols=bits*colmux,
               array_cell=f"{name}_array", pair_cell="BitPair_NN", via_layer=[35, 0], dbu=ly.dbu,
               col_pitch_dbu=w, pair_vias=vias, pair_subckts=subckts,
               base_gds=Path(base_gds).name, base_spi=Path(base_spi).name)
    assert nn.bbox().width() > 0
    return tpl


def calib_image(words: int, bits: int, colmux: int) -> list[int]:
    """Every bit pair variant: column c % 4 = 0 PP, 1 PN, 2 NP, 3 NN (same for every bit)."""
    mask = (1 << bits) - 1
    img = []
    for a in range(words):
        r, k = a//colmux, a % colmux
        prog = {0: (1, 1), 1: (1, 0), 2: (0, 1), 3: (0, 0)}[k % 4][r % 2]
        img.append(0 if prog else mask)
    return img


# ---------------------------------------------------------------------------- main
def find(tpl_path: Path, fname: str, sub: str, given: Path | None) -> Path:
    if given:
        return given
    for d in (tpl_path.parent, tpl_path.parent.parent / sub):
        if (d / fname).exists():
            return d / fname
    raise SystemExit(f"{fname} not found next to {tpl_path} or in ../{sub}/ (use --base-{sub[:3]})")


def patch(tpl_path: Path, hexf: Path, out: Path, stem: str | None = None, base_gds: Path | None = None,
          base_spi: Path | None = None) -> dict:
    tpl = json.loads(Path(tpl_path).read_text())
    image = read_hex(hexf, tpl["words"], tpl["bits"])
    bitsrc = array_bits(image, tpl["bits"], tpl["colmux"])
    stem = stem or tpl["name"]
    out.mkdir(parents=True, exist_ok=True)
    gds, prog = out / f"{stem}.gds", out / f"{stem}_prog.gds"
    n = patch_gds(tpl, find(tpl_path, tpl["base_gds"], "gds", base_gds), bitsrc, gds, prog)
    spi = out / f"{stem}.spi"
    spi.write_text(patch_spi(tpl, find(tpl_path, tpl["base_spi"], "spice", base_spi), bitsrc))
    hx = out / f"{stem}.hex"
    hexw = (tpl["bits"] + 3)//4
    hx.write_text("".join(f"{v:0{hexw}x}\n" for v in image))
    zeros = sum(row.count(0) for row in bitsrc)
    assert n == zeros, (n, zeros)
    return dict(gds=gds, prog=prog, spi=spi, hex=hx, vias=n)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("template", type=Path, help="<macro>_patch.json")
    ap.add_argument("hex", type=Path, help="image: one hex word per line")
    ap.add_argument("--out", type=Path, default=Path("."))
    ap.add_argument("--name", default=None, help="output file stem (default: the macro name; the cell "
                                                 "names stay the macro's)")
    ap.add_argument("--base-gds", type=Path, default=None)
    ap.add_argument("--base-spi", type=Path, default=None)
    ap.add_argument("--check", action="store_true", help="only check that the hex file fits the macro")
    a = ap.parse_args()
    tpl = json.loads(a.template.read_text())
    try:
        read_hex(a.hex, tpl["words"], tpl["bits"])
    except ValueError as e:
        sys.exit(f"error: {e}")
    if a.check:
        print(f"{a.hex}: fits {tpl['name']} ({tpl['words']} words x {tpl['bits']} bits)")
        return
    r = patch(a.template, a.hex, a.out, a.name, a.base_gds, a.base_spi)
    print(f"{tpl['name']}: {r['vias']} programming vias; wrote {r['gds']}, {r['prog']}, {r['spi']}, {r['hex']}")


if __name__ == "__main__":
    main()

# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

from collections import defaultdict

from cocotb_coverage.coverage import CoverCross, CoverPoint, coverage_db


def _has(sample, b):
    return b in sample


class BlockCoverage:
    """Coverage shared by every block test, in the cocotb-coverage database:

      <block>.regs.<reg>.<field>  rd / wr, and rd=0, rd=1, wr=0, wr=1 for
                                  1-bit fields: built from the RDL; a
                                  constant (sw=r, hw=r) gets only its reset
                                  value
      ign_bus                     (op, size) pairs the block cannot issue,
                                  e.g. [("rd", "byte")]
      <block>.bus.op, .size, .op_x_size, .rsp
                                  every SBUS frame seen by the monitor

    Block-specific coverage goes under <block>.func with plain
    cocotb-coverage CoverPoint / CoverCross decorators in the test module.
    """

    def __init__(self, block, ral=None, bus_errors=False, ign_bus=()):
        self.block = block
        self._ign_bus = list(ign_bus)
        self._fields = {}
        if ral is not None:
            for reg in ral.regs.values():
                self._add_reg(ral, reg)
        self._bus = self._bus_points(bus_errors)

    def _add_reg(self, ral, reg):
        rname = reg.full_inst_name.split(".", 1)[1]
        samplers = []
        for f in reg.fields:
            p = ral.field_props(reg, f)
            bins = []
            const = p["sw"] == "r" and p["hw"] in ("r", "na") and p["reset"] is not None
            if p["sw"] in ("r", "rw"):
                bins.append("rd")
                if f.width == 1:
                    bins += [f"rd={p['reset']}"] if const else ["rd=0", "rd=1"]
            if p["sw"] in ("w", "rw"):
                bins.append("wr")
                if f.width == 1:
                    bins += ["wr=0", "wr=1"]
            name = f"{self.block}.regs.{rname}.{f.inst_name}"

            def sample(tags):
                pass

            samplers.append((f, p, CoverPoint(name, rel=_has, bins=bins, inj=False)(sample)))
        self._fields[reg.address] = samplers

    def sample_reg(self, ral, addr, op, data):
        for f, p, sampler in self._fields.get(addr, []):
            if (op == "rd" and p["sw"] == "w") or (op == "wr" and p["sw"] == "r"):
                continue
            v = (data >> f.lsb) & ((1 << f.width) - 1)
            tags = {op}
            if f.width == 1:
                tags.add(f"{op}={v}")
            sampler(tags)

    def _bus_points(self, errors):
        b = f"{self.block}.bus"

        @CoverPoint(f"{b}.op", xf=lambda t: "wr" if t.we else "rd", bins=["rd", "wr"])
        @CoverPoint(f"{b}.size", xf=lambda t: t.size, bins=["byte", "half", "word"])
        @CoverCross(f"{b}.op_x_size", items=[f"{b}.op", f"{b}.size"], ign_bins=self._ign_bus)
        def sample(t):
            pass

        if errors:
            sample = CoverPoint(f"{b}.rsp", xf=lambda t: "err" if t.err else "ok",
                                bins=["ok", "err"])(sample)
        return sample

    def sample_bus(self, txn):
        self._bus(txn)


def export(path):
    coverage_db.export_to_yaml(str(path))


def summarize(db, out=print):
    """Print block / group coverage and the holes from a merged
    cocotb-coverage YAML database (dict). Returns the overall percentage."""
    blocks = defaultdict(dict)
    for name, item in db.items():
        parts = name.split(".")
        if len(parts) == 2:
            blocks[parts[0]][parts[1]] = item
    total_cov = total_size = 0
    out(f"{'block':14} {'group':6} {'covered':>9} {'%':>6}")
    for blk in sorted(blocks):
        for grp, item in sorted(blocks[blk].items()):
            cov, size = item["coverage"], item["size"]
            total_cov += cov
            total_size += size
            pct = 100.0 * cov / size if size else 100.0
            out(f"{blk:14} {grp:6} {cov:>4}/{size:<4} {pct:6.1f}")
    pct = 100.0 * total_cov / total_size if total_size else 100.0
    out(f"{'all':14} {'':6} {total_cov:>4}/{total_size:<4} {pct:6.1f}")
    holes = []
    for name, item in sorted(db.items()):
        hits = item.get("bins:_hits")
        if not hits:
            continue
        need = item.get("at_least", 1)
        missing = [str(k) for k, v in hits.items() if v < need]
        if missing:
            holes.append((name, missing))
    if holes:
        out("")
        out("Holes (bins not hit):")
        for name, missing in holes:
            shown = ", ".join(missing[:8]) + (f", ... ({len(missing)} bins)" if len(missing) > 8 else "")
            out(f"  {name}: {shown}")
    return pct

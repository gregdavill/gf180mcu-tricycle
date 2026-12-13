# SPDX-License-Identifier: Apache-2.0
from collections import defaultdict

import odb

from reader import click, click_odb


@click.command()
@click.option("--bin", "bin_um", type=float, required=True)
@click.option("--max-fanout", type=int, required=True)
@click.option("--tie-cell", "tie_cells", multiple=True, required=True)
@click_odb
def main(reader, bin_um, max_fanout, tie_cells):
    block = reader.block
    dbu = block.getDbUnitsPerMicron()
    step = int(bin_um * dbu)
    total_before = total_after = 0
    for master_name in tie_cells:
        bins = defaultdict(list)
        for inst in block.getInsts():
            if inst.getMaster().getName() != master_name:
                continue
            out = [it for it in inst.getITerms() if it.isOutputSignal()]
            if len(out) != 1 or out[0].getNet() is None:
                continue
            net = out[0].getNet()
            loads = [it for it in net.getITerms() if it.isInputSignal()]
            if net.getBTerms() or not loads:
                continue
            x, y = inst.getLocation()
            bins[(x // step, y // step)].append((inst, net, loads))
        before = sum(len(v) for v in bins.values())
        removed = 0
        for ties in bins.values():
            keep = None
            for inst, net, loads in ties:
                if keep is not None and keep[2] + len(loads) <= max_fanout:
                    for it in loads:
                        it.disconnect()
                        it.connect(keep[1])
                    keep[2] += len(loads)
                    odb.dbInst.destroy(inst)
                    odb.dbNet.destroy(net)
                    removed += 1
                else:
                    keep = [inst, net, len(loads)]
        total_before += before
        total_after += before - removed
        print(f"[INFO] {master_name}: {before} -> {before - removed} tie cells")
    print(f"[INFO] tie cells merged: {total_before} -> {total_after}")


if __name__ == "__main__":
    main()

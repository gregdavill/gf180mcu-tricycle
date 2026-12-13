#!/usr/bin/env python3
"""Add ANTENNAGATEAREA to a macro LEF's input pins, from its SPICE netlist.

Usage: lef_antenna.py MACRO.lef MACRO.spi [MACRO]

The c4m-flexmem generator writes LEFs without antenna data, so OpenROAD's
antenna repair sees no gate behind the macro inputs and leaves long wires
to them unprotected (KLayout's antenna deck, which reads the layout, flags
them: ANT.16 on Metal3-5). For each INPUT pin this sums W x L of every
transistor gate on that net through the netlist hierarchy and writes
"ANTENNAGATEAREA <um2> ;" after the pin's DIRECTION line (an existing
value is replaced). The LEF is rewritten in place.
"""

import functools
import re
import sys
from pathlib import Path


def parse_spice(path):
    subs, cur = {}, None
    for line in Path(path).read_text().splitlines():
        t = line.split()
        if not t or t[0].startswith("*"):
            continue
        k = t[0].lower()
        if k == ".subckt":
            cur = t[1]
            subs[cur] = {"ports": t[2:], "inst": []}
        elif k == ".ends":
            cur = None
        elif cur and k[0] == "m":
            p = dict(x.split("=") for x in t[6:] if "=" in x)
            subs[cur]["inst"].append(("M", t[2], float(p["l"]) * float(p["w"]) * 1e12))
        elif cur and k[0] == "x":
            args = [x for x in t[1:] if "=" not in x]
            subs[cur]["inst"].append(("X", args[-1], args[:-1]))
    return subs


def gate_areas(subs, top):
    @functools.lru_cache(None)
    def port_area(name):
        s = subs[name]
        area = {}
        for i in s["inst"]:
            if i[0] == "M":
                area[i[1]] = area.get(i[1], 0.0) + i[2]
            elif i[1] in subs:
                sub = port_area(i[1])
                for formal, actual in zip(subs[i[1]]["ports"], i[2]):
                    if formal in sub:
                        area[actual] = area.get(actual, 0.0) + sub[formal]
        return {p: area[p] for p in s["ports"] if p in area}

    return port_area(top)


def main():
    lef, spi = Path(sys.argv[1]), sys.argv[2]
    top = sys.argv[3] if len(sys.argv) > 3 else lef.stem
    areas = gate_areas(parse_spice(spi), top)
    lines = lef.read_text().splitlines(keepends=True)
    out, pin, n = [], None, 0
    for line in lines:
        m = re.match(r"\s*PIN (\S+)", line)
        if m:
            pin = m.group(1)
        if re.match(r"\s*ANTENNAGATEAREA ", line):
            continue
        out.append(line)
        if pin and re.match(r"\s*DIRECTION INPUT ;", line):
            if pin not in areas:
                sys.exit(f"{lef}: input pin {pin} has no gate in {spi}")
            indent = line[: len(line) - len(line.lstrip())]
            out.append(f"{indent}ANTENNAGATEAREA {areas[pin]:.4f} ;\n")
            n += 1
        if re.match(r"\s*END (\S+)", line) and pin and line.split()[1] == pin:
            pin = None
    lef.write_text("".join(out))
    print(f"{lef}: ANTENNAGATEAREA on {n} input pins")


if __name__ == "__main__":
    main()

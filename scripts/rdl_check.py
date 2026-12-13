# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import argparse
import glob
import os
import re
import sys

from systemrdl import RDLCompiler, RDLCompileError
from systemrdl.node import AddrmapNode, FieldNode, MemNode, RegNode
from systemrdl.rdltypes import OnReadType, OnWriteType

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RDL = os.path.join(ROOT, "rdl")
REGS = os.path.join(ROOT, "docs", "common", "regs")
SOC_MAP = os.path.join(ROOT, "fw", "lib", "soc_map.h")
TOP = "tricycle"

DOCS = {
    "clic": ["clic.adoc"],
    "dma": ["dma.adoc"],
    "dm": ["debug.adoc"],
    "gpio": ["gpio.adoc"],
    "i2c": ["i2c.adoc"],
    "mailbox": ["mailbox.adoc"],
    "psm": ["psm.adoc"],
    "psm_bridge": ["psm-bridge.adoc"],
    "spi": ["spi.adoc"],
    "sysctl": ["sysctl.adoc", "watchdog.adoc"],
    "timer": ["timer.adoc"],
    "uart": ["uart.adoc"],
}

SOC_BASES = {
    "ROM_BASE": "rom",
    "GRAM_BASE": "gram",
    "COREMEM_BASE": "coremem",
    "GPIOA_BASE": "gpioa",
    "GPIOB_BASE": "gpiob",
    "PSM0_BASE": "psm0",
    "PSM0_BR_BASE": "psm0_bridge",
    "PSM1_BASE": "psm1",
    "PSM1_BR_BASE": "psm1_bridge",
    "TIMER0_BASE": "timer0",
    "UART_BASE": "uart",
    "SPI_BASE": "spi",
    "I2C_BASE": "i2c",
    "DMA_BASE": "dma",
    "MBOX_BASE": "mailbox",
    "SYSCTL_BASE": "sysctl",
    "FLASH_BASE": "flash",
    "PSRAM_BASE": "psram",
    "CLIC_BASE": "clic",
}

ACCESS_ALIASES = {
    "RW1C": "W1C",
    "W1": "WO",
    "W": "WO",
}

HEADING = re.compile(r"^={4,5} (.+?) \(((?:offsets?|DMI) )?(.+)\)\s*$")
FIELD_ROW = re.compile(r"^\|((?:\[\d+(?::\d+)?\],?\s*)+)\|([^|]*)\|([^|]*)\|([^|]*)\|")
BITS = re.compile(r"\[(\d+)(?::(\d+))?\]")
DOC_SCALE = {"debug.adoc": 4}
MAP_ROW = re.compile(r"^\|(0x[0-9A-Fa-f_]+)\s*\|([^|]*)\|([^|]*)\|([^|]*)\|")


def norm(name):
    name = re.sub(r"__\w+?__", "", name.lower())
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\[.*?\]", "", name))


def name_matches(rdl_name, doc_name):
    if not re.fullmatch(r"[A-Za-z0-9_]+", doc_name):
        return True
    return norm(rdl_name) == norm(doc_name)


def parse_int(text):
    text = text.strip().replace("_", "")
    try:
        return int(text, 0)
    except ValueError:
        return None


def field_access(f):
    sw = f.get_property("sw")
    onwrite = f.get_property("onwrite")
    onread = f.get_property("onread")
    if onwrite == OnWriteType.woclr:
        return "W1C"
    if onwrite == OnWriteType.woset:
        return "W1S"
    if onwrite == OnWriteType.wot:
        return "W1T"
    if onread == OnReadType.rset:
        return "RS"
    if sw.name == "r":
        return "RC" if onread == OnReadType.rclr else "RO"
    if sw.name == "w":
        return "WO"
    return "RW"


def doc_access(text):
    tokens = [t.strip() for t in re.split(r"[,/]| \(", text) if t.strip()]
    return {ACCESS_ALIASES.get(t, t) for t in tokens}


def reg_reset(reg):
    value = 0
    known = False
    for f in reg.fields():
        r = f.get_property("reset")
        if isinstance(r, int):
            value |= r << f.lsb
            known = True
    return value if known else None


def doc_sections(path):
    sections = []
    current = None
    header = None
    rows = []
    with open(path) as fh:
        for line in fh:
            m = HEADING.match(line)
            if m:
                current = {"names": [n.strip() for n in m.group(1).split(",")],
                           "kind": (m.group(2) or "").strip(),
                           "where": m.group(3), "fields": []}
                sections.append(current)
                continue
            if line.startswith("[[tab-") and line.rstrip().endswith("-map]]"):
                current = None
            if line.startswith("|===") or line.startswith("[["):
                header = None
            elif header is None and line.startswith("|") and not line.startswith("|0x"):
                header = line.split("|")[1].strip()
            m = FIELD_ROW.match(line)
            if m and current is not None:
                bits = BITS.findall(m.group(1))
                names = [n.strip() for n in m.group(2).split(",")]
                if len(names) != len(bits):
                    names = [m.group(2).strip()] * len(bits)
                for (hi, lo), name in zip(bits, names):
                    msb = int(hi)
                    lsb = int(lo) if lo else msb
                    current["fields"].append((lsb, msb, name,
                                              m.group(3).strip(),
                                              m.group(4).strip()))
                continue
            m = MAP_ROW.match(line)
            if m and current is None and header in ("Offset", "Address"):
                rows.append((parse_int(m.group(1)), m.group(2).strip(),
                             m.group(3).strip(), m.group(4).strip()))
    return sections, rows


def section_offsets(section):
    where = section["where"]
    if section["kind"] not in ("offset", "offsets", "DMI", ""):
        return None
    if "+" in where or " x " in where or "CSR" in where or "IR" in where:
        return None
    parts = [parse_int(p) for p in re.split(r",| and ", where)]
    if not parts or any(p is None for p in parts):
        return None
    scale = 4 if section["kind"] == "DMI" else 1
    return [p * scale for p in parts]


class Report:
    def __init__(self):
        self.errors = 0

    def err(self, where, msg):
        self.errors += 1
        print(f"{where}: {msg}")


def find_reg(block, name, mems=False):
    kinds = (RegNode, MemNode) if mems else RegNode
    for reg in block.descendants(unroll=False):
        if isinstance(reg, kinds) and norm(reg.inst_name) == norm(name):
            return reg
    return None


def check_fields(rep, where, reg, fields):
    by_lsb = {f.lsb: f for f in reg.fields()}
    seen = set()
    for lsb, msb, name, access, reset in fields:
        if name in ("-", "") or access == "-":
            continue
        f = by_lsb.get(lsb)
        if f is None or f.msb != msb:
            rep.err(where, f"field {name} [{msb}:{lsb}] not in the RDL")
            continue
        seen.add(lsb)
        if not name_matches(f.inst_name, name):
            rep.err(where, f"field [{msb}:{lsb}] is {f.inst_name}, doc {name}")
        got = field_access(f)
        if got not in doc_access(access):
            rep.err(where, f"field {f.inst_name} access {got}, doc {access}")
        r = f.get_property("reset")
        want = parse_int(reset)
        if reset == "-" and r is not None:
            rep.err(where, f"field {f.inst_name} reset {r:#x}, doc none")
        elif want is not None and r != want:
            shown = "none" if r is None else f"{r:#x}"
            rep.err(where, f"field {f.inst_name} reset {shown}, doc {reset}")
    if fields:
        for f in reg.fields():
            if f.lsb not in seen:
                rep.err(where, f"field {f.inst_name} [{f.msb}:{f.lsb}] not in the doc")


def check_block(rep, block, docs):
    known = set()
    for doc in docs:
        sections, rows = doc_sections(os.path.join(REGS, doc))
        known |= {norm(r[1]) for r in rows}
        known |= {norm(n) for sec in sections for n in sec["names"]}
        scale = DOC_SCALE.get(doc, 1)
        for offset, name, access, reset in rows:
            if offset is not None:
                offset *= scale
            if offset is None or not re.fullmatch(r"\w+", name):
                continue
            where = f"{block.inst_name}.{name.lower()} ({doc})"
            reg = find_reg(block, name, mems=True)
            if reg is None:
                rep.err(where, "register not in the RDL")
                continue
            if isinstance(reg, MemNode):
                if reg.address_offset != offset:
                    rep.err(where, f"offset {reg.address_offset:#x}, doc {offset:#x}")
                continue
            if reg.address_offset != offset and not reg.is_array:
                rep.err(where, f"offset {reg.address_offset:#x}, doc {offset:#x}")
            want = parse_int(reset)
            got = reg_reset(reg)
            if want is not None and got is not None and got != want:
                rep.err(where, f"reset {got:#x}, doc {reset}")
        for section in sections:
            offsets = section_offsets(section)
            names = section["names"]
            if offsets is not None and len(offsets) != len(names):
                offsets = None
            for i, name in enumerate(names):
                if not re.fullmatch(r"\w+", name):
                    continue
                where = f"{block.inst_name}.{name.lower()} ({doc})"
                reg = find_reg(block, name, mems=True)
                if isinstance(reg, MemNode):
                    continue
                if reg is None:
                    if section["kind"] in ("offset", "offsets", "DMI"):
                        rep.err(where, "register not in the RDL")
                    continue
                if offsets is not None and reg.address_offset != offsets[i]:
                    rep.err(where, f"offset {reg.address_offset:#x}, doc {offsets[i]:#x}")
                fields = section["fields"]
                own = [f for f in fields if norm(f[2]) == norm(name)]
                if len(names) > 1 and own:
                    fields = [(lsb, msb, "*", acc, rst) for lsb, msb, _, acc, rst in own]
                elif i > 0:
                    continue
                check_fields(rep, where, reg, fields)


    for node in block.descendants(unroll=False):
        if isinstance(node, (RegNode, MemNode)) and norm(node.inst_name) not in known:
            rep.err(f"{block.inst_name}.{node.inst_name}", "not in the docs")


def check_top(rep, top):
    soc = {}
    with open(SOC_MAP) as fh:
        for line in fh:
            m = re.match(r"#define\s+(\w+_BASE)\s+(0x[0-9A-Fa-f]+)", line)
            if m:
                soc[m.group(1)] = int(m.group(2), 16)
    children = {c.inst_name: c for c in top.children()}
    for macro, inst in SOC_BASES.items():
        node = children.get(inst)
        if node is None:
            rep.err(f"{TOP}.{inst}", "not in the top-level map")
        elif node.absolute_address != soc[macro]:
            rep.err(f"{TOP}.{inst}",
                    f"at {node.absolute_address:#010x}, soc_map.h {macro} = {soc[macro]:#010x}")
    for macro in soc:
        if macro not in SOC_BASES:
            rep.err(macro, "soc_map.h base not checked")


def where(node):
    if node.is_array and node.current_idx is None:
        dims = "".join(f"[{d}]" for d in node.array_dimensions)
        return f"{node.raw_absolute_address:#010x} {node.inst_name}{dims} += {node.array_stride:#x}"
    try:
        return f"{node.absolute_address:#010x} {node.inst_name}"
    except ValueError:
        return f"{node.raw_absolute_address:#010x} {node.inst_name}"


def dump(node, depth=0):
    pad = "  " * depth
    if isinstance(node, RegNode):
        r = reg_reset(node)
        rs = "-" if r is None else f"{r:#010x}"
        print(f"{pad}{where(node)} reset {rs}")
        for f in node.fields():
            fr = f.get_property("reset")
            fs = "-" if fr is None else f"{fr:#x}"
            print(f"{pad}  [{f.msb}:{f.lsb}] {f.inst_name} {field_access(f)} {fs}")
        return
    size = f" size {node.size:#x}" if isinstance(node, (MemNode, AddrmapNode)) else ""
    print(f"{pad}{where(node)}{size}")
    for c in node.children(unroll=False):
        dump(c, depth + 1)


def main():
    ap = argparse.ArgumentParser(description="Compile rdl/*.rdl and check them against the register docs and soc_map.h")
    ap.add_argument("blocks", nargs="*", help="block names (default: every rdl/*.rdl)")
    ap.add_argument("--dump", action="store_true", help="print the elaborated map")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(RDL, "*.rdl")))
    names = [os.path.splitext(os.path.basename(f))[0] for f in files]
    blocks = args.blocks or names
    rep = Report()
    for name in blocks:
        path = os.path.join(RDL, name + ".rdl")
        rdlc = RDLCompiler()
        try:
            rdlc.compile_file(path, incl_search_paths=[RDL])
            root = rdlc.elaborate(top_def_name=name)
        except RDLCompileError:
            rep.err(path, "does not compile")
            continue
        top = root.top
        if args.dump:
            dump(top)
        if name == TOP:
            check_top(rep, top)
        elif name in DOCS:
            check_block(rep, top, DOCS[name])
    print(f"rdl: {len(blocks)} files, {rep.errors} errors")
    sys.exit(1 if rep.errors else 0)


if __name__ == "__main__":
    main()

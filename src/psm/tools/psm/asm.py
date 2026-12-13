# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause
"""PSM assembler (src/psm/SPEC.md section 7.2).

    label:  op args   side(name=V, ...)  [dly]     ; comment

Directives: .lane NAME N, .define NAME VALUE, .wrap_target, .wrap
Instructions:
    jmp [cond] target
    wait POL pin|edge|irq IDX [clr]
    shift out|in|out+in pins|pindirs|x|null wN [ddr] [xN|xY]
    push [if] [noblock]          pull [if] [noblock]
    mov DST, [~|::|bswap] SRC
    set DST, VALUE
    irq set|clear|wait N
    nop
"""

import re
import sys
from dataclasses import dataclass, field as dfield

from . import isa


class AsmError(Exception):
    pass


@dataclass
class Program:
    words: list
    labels: dict
    wrap_bot: int = 0
    wrap_top: int = None
    lanes: dict = dfield(default_factory=dict)
    wide: int = None
    source: list = dfield(default_factory=list)

    def __post_init__(self):
        if self.wrap_top is None:
            self.wrap_top = len(self.words) - 1


def _num(tok, defines):
    tok = tok.strip()
    if tok in defines:
        return defines[tok]
    try:
        return int(tok.replace("_", ""), 0)
    except ValueError:
        raise AsmError(f"bad number '{tok}'") from None


_SIDE_RE = re.compile(r"side\s*\(([^)]*)\)")
_DLY_RE = re.compile(r"\[\s*([^\]]+)\]\s*$")


def assemble(text, defines=None):
    defines = dict(defines or {})
    lanes = {}
    labels = {}
    lines = []
    wrap_bot, wrap_top = 0, None

    addr = 0
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        while True:
            m = re.match(r"^([A-Za-z_]\w*)\s*:\s*(.*)$", line)
            if not m:
                break
            if m.group(1) in labels:
                raise AsmError(f"line {lineno}: duplicate label '{m.group(1)}'")
            labels[m.group(1)] = addr
            line = m.group(2).strip()
        if not line:
            continue
        if line.startswith("."):
            parts = line.split()
            d = parts[0]
            if d == ".lane":
                lanes[parts[1]] = _num(parts[2], defines)
            elif d == ".define":
                defines[parts[1]] = _num(parts[2], defines)
            elif d == ".wrap_target":
                wrap_bot = addr
            elif d == ".wrap":
                wrap_top = addr - 1
            else:
                raise AsmError(f"line {lineno}: unknown directive {d}")
            continue
        lines.append((lineno, line))
        addr += 1

    prog = Program(words=[], labels=labels, wrap_bot=wrap_bot, lanes=lanes)
    for lineno, line in lines:
        try:
            prog.words.append(_instr(line, labels, lanes, defines, prog))
        except AsmError as e:
            raise AsmError(f"line {lineno}: {e}: {line}") from None
        prog.source.append(line)
    if len(prog.words) > 128:
        raise AsmError(f"program has {len(prog.words)} words, IMEM holds 128")
    prog.wrap_top = wrap_top if wrap_top is not None else len(prog.words) - 1
    return prog


def _instr(line, labels, lanes, defines, prog):
    side = {}
    m = _SIDE_RE.search(line)
    if m:
        for item in m.group(1).split(","):
            if not item.strip():
                continue
            name, val = (s.strip() for s in item.split("="))
            if name not in lanes:
                raise AsmError(f"unknown lane '{name}'")
            if val not in isa.LANE_VALUES:
                raise AsmError(f"bad lane value '{val}'")
            side[lanes[name]] = isa.LANE_VALUES[val]
        line = line[:m.start()] + line[m.end():]
    dly = 0
    m = _DLY_RE.search(line)
    if m:
        dly = _num(m.group(1), defines)
        line = line[:m.start()]
    toks = line.replace(",", " ").split()
    op, args = toks[0].lower(), toks[1:]

    def target(tok):
        if tok in labels:
            return labels[tok]
        return _num(tok, defines)

    if op == "nop":
        return isa.encode(isa.OP_MOV, (isa.MOV_DST["y"] << 9) | (isa.MOV_SRC["y"] << 4),
                          dly, side)
    if op == "jmp":
        if len(args) == 1:
            cond, tgt = "", args[0]
        elif len(args) == 2:
            cond, tgt = args
        else:
            raise AsmError("jmp takes [cond] target")
        if cond not in isa.JMP_CONDS:
            raise AsmError(f"bad condition '{cond}'")
        a = target(tgt)
        if not 0 <= a < 128:
            raise AsmError("jump target out of range")
        return isa.encode(isa.OP_JMP, (isa.JMP_CONDS[cond] << 8) | a, dly, side)
    if op == "wait":
        if len(args) < 3:
            raise AsmError("wait takes POL SRC IDX [clr] [late]")
        pol = _num(args[0], defines)
        if args[1] not in isa.WAIT_SRCS:
            raise AsmError(f"bad wait source '{args[1]}'")
        idx = _num(args[2], defines)
        clr = late = 0
        for t in args[3:]:
            if t == "clr":
                clr = 1
            elif t == "late":
                late = 1
            else:
                raise AsmError(f"unexpected '{t}'")
        if pol not in (0, 1) or not 0 <= idx < 32:
            raise AsmError("bad polarity or index")
        return isa.encode(isa.OP_WAIT, (pol << 11) | (isa.WAIT_SRCS[args[1]] << 9) |
                          (clr << 8) | (late << 7) | idx, dly, side)
    if op == "shift":
        dirs = args[0]
        oe = int("out" in dirs.split("+"))
        ie = int("in" in dirs.split("+"))
        if not (oe or ie) or dirs not in ("out", "in", "out+in"):
            raise AsmError(f"bad direction '{dirs}'")
        if args[1] not in isa.SHIFT_AUX:
            raise AsmError(f"bad shift target '{args[1]}'")
        aux = isa.SHIFT_AUX[args[1]]
        if oe and ie and aux != isa.AUX_PINS:
            raise AsmError("out+in must use pins")
        if ie and aux == isa.AUX_PINDIRS:
            raise AsmError("in from pindirs is not defined")
        w, ddr, n = None, 0, 1
        for t in args[2:]:
            if re.fullmatch(r"w\d+", t):
                wv = int(t[1:])
                if wv in isa.SHIFT_W:
                    w = isa.SHIFT_W[wv]
                elif wv in (8, 16, 32):
                    if prog.wide not in (None, wv):
                        raise AsmError(f"w{wv} conflicts with w{prog.wide} (one WIDE)")
                    prog.wide = wv
                    w = 3
                else:
                    raise AsmError(f"bad width '{t}'")
            elif t == "ddr":
                ddr = 1
            elif t == "xY":
                n = 0
            elif re.fullmatch(r"x\w+", t):
                n = _num(t[1:], defines)
                if not 1 <= n <= 31:
                    raise AsmError("step count must be 1-31 (or xY)")
            else:
                raise AsmError(f"unexpected '{t}'")
        if w is None:
            raise AsmError("missing width wN")
        return isa.encode(isa.OP_SHIFT, (oe << 11) | (ie << 10) | (w << 8) | (ddr << 7) |
                          (aux << 5) | n, dly, side)
    if op in ("push", "pull"):
        f_if = int("if" in args)
        blk = 0 if "noblock" in args else 1
        for t in args:
            if t not in ("if", "noblock", "block"):
                raise AsmError(f"unexpected '{t}'")
        return isa.encode(isa.OP_FIFO, ((op == "pull") << 11) | (f_if << 10) | (blk << 9),
                          dly, side)
    if op == "mov":
        if len(args) < 2:
            raise AsmError("mov takes DST, SRC")
        dst, rest = args[0], args[1:]
        mop = isa.MOV_OP_NONE
        src = None
        for t in rest:
            if t == "bswap":
                mop = isa.MOV_OP_BSWAP
            elif t.startswith("~"):
                mop, src = isa.MOV_OP_INV, t[1:]
            elif t.startswith("::"):
                mop, src = isa.MOV_OP_REV, t[2:]
            else:
                src = t
        if dst not in isa.MOV_DST or src not in isa.MOV_SRC:
            raise AsmError("bad mov operand")
        return isa.encode(isa.OP_MOV, (isa.MOV_DST[dst] << 9) | (mop << 7) |
                          (isa.MOV_SRC[src] << 4), dly, side)
    if op == "set":
        if len(args) != 2 or args[0] not in isa.SET_DST:
            raise AsmError("set takes DST VALUE")
        v = _num(args[1], defines)
        if not 0 <= v < 1024:
            raise AsmError("set value must be 0-1023")
        return isa.encode(isa.OP_SET, (isa.SET_DST[args[0]] << 10) | v, dly, side)
    if op == "irq":
        if len(args) != 2 or args[0] not in isa.IRQ_MODES:
            raise AsmError("irq takes set|clear|wait N")
        n = _num(args[1], defines)
        if not 0 <= n < 8:
            raise AsmError("irq flag must be 0-7")
        return isa.encode(isa.OP_IRQ, (isa.IRQ_MODES[args[0]] << 10) | n, dly, side)
    raise AsmError(f"unknown instruction '{op}'")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Assemble a PSM program")
    ap.add_argument("src")
    ap.add_argument("-o", "--out", help="output file (hex words, one per line)")
    a = ap.parse_args(argv)
    with open(a.src) as f:
        prog = assemble(f.read())
    out = "".join(f"{w:08x}\n" for w in prog.words)
    if a.out:
        with open(a.out, "w") as f:
            f.write(out)
    else:
        sys.stdout.write(out)
    print(f"; {len(prog.words)} words, wrap {prog.wrap_bot}..{prog.wrap_top}"
          + (f", WIDE {prog.wide}" if prog.wide else ""), file=sys.stderr)


if __name__ == "__main__":
    main()

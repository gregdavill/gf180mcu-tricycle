# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause
"""PSM instruction encoding (src/psm/SPEC.md section 7).

Format: [31:28] OP  [27:24] DLY  [23:12] SIDE  [11:0] ARGS
SIDE lane n = bits [14+3n:12+3n] = {EN, R, F}.
"""

OP_JMP, OP_WAIT, OP_SHIFT, OP_FIFO, OP_MOV, OP_SET, OP_IRQ = range(7)

JMP_CONDS = {
    "": 0, "!x": 1, "x--": 2, "!y": 3, "y--": 4, "x!=y": 5, "pin": 6, "!pin": 7,
    "!osre": 8, "txe": 9, "!txe": 10, "rxf": 11,
}

WAIT_PIN, WAIT_EDGE, WAIT_IRQ = range(3)
WAIT_SRCS = {"pin": WAIT_PIN, "edge": WAIT_EDGE, "irq": WAIT_IRQ}

SHIFT_W = {1: 0, 2: 1, 4: 2}
AUX_PINS, AUX_PINDIRS, AUX_X, AUX_NULL = range(4)
SHIFT_AUX = {"pins": AUX_PINS, "pindirs": AUX_PINDIRS, "x": AUX_X, "null": AUX_NULL}

MOV_DST = {"pins": 0, "pindirs": 1, "x": 2, "y": 3, "isr": 4, "osr": 5, "pc": 6}
MOV_SRC = {"pins": 0, "x": 1, "y": 2, "null": 3, "isr": 4, "osr": 5, "status": 6,
           "irqf": 7}
MOV_OP_NONE, MOV_OP_INV, MOV_OP_REV, MOV_OP_BSWAP = range(4)

SET_DST = {"pins": 0, "pindirs": 1, "x": 2, "y": 3}

IRQ_SET, IRQ_CLEAR, IRQ_WAIT = range(3)
IRQ_MODES = {"set": IRQ_SET, "clear": IRQ_CLEAR, "wait": IRQ_WAIT}

LANE_VALUES = {"0": (0, 0), "1": (1, 1), "CLK": (0, 1), "NCLK": (1, 0)}


def field(word, hi, lo):
    return (word >> lo) & ((1 << (hi - lo + 1)) - 1)


def encode(op, args, dly=0, side=None):
    """side: {lane: (r, f)} for the lanes with EN = 1."""
    if not 0 <= dly <= 15:
        raise ValueError(f"delay {dly} out of range 0-15")
    if not 0 <= args < (1 << 12):
        raise ValueError(f"args 0x{args:x} out of range")
    s = 0
    for lane, (r, f) in (side or {}).items():
        s |= (0b100 | (r << 1) | f) << (3 * lane)
    return (op << 28) | (dly << 24) | (s << 12) | args


def decode_side(word):
    """{lane: (r, f)} for the lanes with EN = 1."""
    side = {}
    for lane in range(4):
        b = field(word, 14 + 3 * lane, 12 + 3 * lane)
        if b & 0b100:
            side[lane] = ((b >> 1) & 1, b & 1)
    return side

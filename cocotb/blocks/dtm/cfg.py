# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

RDL = None

TOPLEVEL = "th_dtm"
SOURCES = [
    "src/jtag/jtag_tap.sv",
    "src/debug/dbg_dtm.sv",
    "cocotb/blocks/dtm/th_dtm.sv",
]

VARIANTS = {
    "chip": {"env": {"IDCODE": 0x1000_1001, "IDLE": 2}},
    "alt": {"parameters": {"IDCODE": 0x2BAD_C0DF, "IDLE": 5},
            "env": {"IDCODE": 0x2BAD_C0DF, "IDLE": 5}},
}

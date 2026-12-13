# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

RDL = None

TOPLEVEL = "th_cjtag"
SOURCES = [
    "src/cjtag/cjtag_pkg.sv",
    "src/cjtag/cjtag_icg.sv",
    "src/cjtag/cjtag_esc.sv",
    "src/cjtag/cjtag_bridge.sv",
    "src/jtag/jtag_tap.sv",
    "cocotb/blocks/cjtag/th_cjtag.sv",
]

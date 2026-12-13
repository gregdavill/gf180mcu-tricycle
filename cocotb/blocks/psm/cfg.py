# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

TOPLEVEL = "th_psm"
SOURCES = [
    "src/sbus/sbus_port.sv",
    "ip/R1W8T_Block_128x32_m2/verilog/R1W8T_Block_128x32_m2.v",
    "ip/R1W8T_Block_128x32_m1/verilog/R1W8T_Block_128x32_m1.v",
    "src/psm/psm_pkg.sv",
    "src/psm/psm_ram.sv",
    "src/psm/psm_fifo.sv",
    "src/psm/psm_pin_in.sv",
    "src/psm/psm_pin_out.sv",
    "src/psm/psm_in_line.sv",
    "src/psm/psm_fetch.sv",
    "src/psm/psm_sel.sv",
    "src/psm/psm_core.sv",
    "src/psm/psm_regs.sv",
    "src/psm/psm.sv",
    "src/psm/psm_sbus.sv",
    "cocotb/blocks/psm/th_psm.sv",
]
VARIANTS = {
    "psm0": {
        "parameters": {"NUM_PINS": 16, "WITH_DBG": 1},
        "rdl": {"DBG": True, "PINS": 16},
        "env": {"PSM_PINS": 16, "PSM_DBG": 1},
    },
    "psm1": {
        "parameters": {"NUM_PINS": 8, "WITH_DBG": 0},
        "rdl": {"DBG": False, "PINS": 8},
        "env": {"PSM_PINS": 8, "PSM_DBG": 0},
    },
}

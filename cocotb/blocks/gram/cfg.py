# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

TOPLEVEL = "th_gram"
SOURCES = [
    "src/mbist/mbist_pkg.sv",
    "src/mbist/mbist_icg.sv",
    "src/mbist/mbist_clkor.sv",
    "src/mbist/mbist_sync.sv",
    "src/mbist/mbist_rst_sync.sv",
    "src/mbist/mbist_req_sync.sv",
    "src/mbist/mbist_clkmux.sv",
    "src/mbist/mbist_1500.sv",
    "src/mbist/mbist_engine.sv",
    "src/mbist/mbist_r1w.sv",
    "src/mbist/sram_r1w.sv",
    "src/mbist/mbist_r1w_wrap.sv",
    "ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v",
    "src/sbus/sbus_port.sv",
    "src/gram/gram.sv",
    "cocotb/blocks/gram/th_gram.sv",
]

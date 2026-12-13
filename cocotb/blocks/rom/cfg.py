# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

TOPLEVEL = "th_rom"
SOURCES = [
    "src/mbist/mbist_pkg.sv",
    "src/mbist/mbist_icg.sv",
    "src/mbist/mbist_clkor.sv",
    "src/mbist/mbist_sync.sv",
    "src/mbist/mbist_rst_sync.sv",
    "src/mbist/mbist_req_sync.sv",
    "src/mbist/mbist_clkmux.sv",
    "src/mbist/mbist_1500.sv",
    "src/mbist/mbist_rom_engine.sv",
    "src/mbist/mbist_rom.sv",
    "src/mbist/rom_block.sv",
    "src/mbist/mbist_rom_wrap.sv",
    "ip/ROM_2048x8/verilog/ROM_2048x8.v",
    "src/core/boot_rom.sv",
    "src/sbus/sbus_port.sv",
    "src/core/rom_sbus.sv",
    "cocotb/blocks/rom/th_rom.sv",
]
PLUSARGS = [f"+ROM_2048x8_hex={ROOT / 'src/core/boot_rom.hex'}"]

# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import os
from pathlib import Path

RDL = None

_root = Path(__file__).resolve().parents[3]
_pdk = os.getenv("PDK_ROOT") or next(
    str(p / "gf180mcu") for p in [_root, *_root.parents] if (p / "gf180mcu/gf180mcuD").is_dir())
_scl = "gf180mcu_as_sc_mcu7t3v3"

TOPLEVEL = "th_io_cell"
SOURCES = [
    f"{_pdk}/gf180mcuD/libs.ref/{_scl}/verilog/{_scl}.v",
    "src/io/io_cell.sv",
    "cocotb/blocks/io_cell/th_io_cell.sv",
]

VARIANTS = {
    "ddr": {"parameters": {"DDR_OUT": 1, "DDR_IN": 1}},
    "sdr": {"parameters": {"DDR_OUT": 0, "DDR_IN": 0}},
    "ddr_out": {"parameters": {"DDR_OUT": 1, "DDR_IN": 0}},
    "ddr_in": {"parameters": {"DDR_OUT": 0, "DDR_IN": 1}},
}

# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import importlib.util
from pathlib import Path

RDL = None

_root = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("mbist_host", _root / "cocotb/mbist.py")
_host = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_host)


def _exp(depth, width):
    image = [_host.rom_word(a, width) for a in range(depth)]
    return _host.RomWrapper(depth, width, 0, image).signature()


TOPLEVEL = "th_mbist"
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
    "src/mbist/mbist_rom_engine.sv",
    "src/mbist/mbist_rom.sv",
    "src/mbist/rom_block.sv",
    "src/mbist/mbist_rom_wrap.sv",
    "cocotb/blocks/mbist/mbist_sram_core.sv",
    "cocotb/blocks/mbist/R1W8T_Block_16x8.sv",
    "cocotb/blocks/mbist/R1W8T_Block_16x32.sv",
    "cocotb/blocks/mbist/mbist_rom_core.sv",
    "cocotb/blocks/mbist/ROM_64x32.sv",
    "cocotb/blocks/mbist/ROM_2048x8.sv",
    "cocotb/blocks/mbist/th_mbist.sv",
]

VARIANTS = {
    "sram8": {"parameters": {"KIND": 0, "DEPTH": 16, "WIDTH": 8, "ROW_LSB": 2, "INST_ID": 5}},
    "sram32": {"parameters": {"KIND": 0, "DEPTH": 16, "WIDTH": 32, "ROW_LSB": 1, "INST_ID": 9}},
    "rom32": {"parameters": {"KIND": 1, "DEPTH": 64, "WIDTH": 32, "INST_ID": 3,
                             "EXP_SIG": _exp(64, 32)}},
    "rom8": {"parameters": {"KIND": 1, "DEPTH": 2048, "WIDTH": 8, "INST_ID": 13,
                            "EXP_SIG": _exp(2048, 8)}},
}

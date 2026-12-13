# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

TOPLEVEL = "th_dma"
SOURCES = [
    "src/sbus/sbus_port.sv",
    "src/sbus/sbus_xbar.sv",
    "src/dma/dma.sv",
    "cocotb/blocks/dma/th_dma.sv",
]

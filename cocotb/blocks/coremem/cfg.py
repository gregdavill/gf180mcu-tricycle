# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

TOPLEVEL = "th_coremem"
RDL = "coremem"
SOURCES = [
    "src/sbus/sbus_port.sv",
    "src/sysctl/coremem.sv",
    "cocotb/blocks/coremem/th_coremem.sv",
]

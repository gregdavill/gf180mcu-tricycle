# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

TOPLEVEL = "th_i2c"
SOURCES = [
    "src/sbus/sbus_port.sv",
    "src/i2c/i2c.sv",
    "cocotb/blocks/i2c/th_i2c.sv",
]

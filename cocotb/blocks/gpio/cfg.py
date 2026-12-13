# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

TOPLEVEL = "th_gpio"
SOURCES = [
    "src/sbus/sbus_port.sv",
    "src/gpio/gpio_cell.sv",
    "src/gpio/gpio.sv",
    "cocotb/blocks/gpio/th_gpio.sv",
]
VARIANTS = {
    "a": {
        "parameters": {"GPIO_NUM": 32, "INIT_ALT": 0xFC, "INIT_PU": 0x400000C4},
        "rdl": {"GPIO_NUM": 32, "PU_RESET": 0x400000C4, "ALT_RESET": 0xFC},
        "env": {"GPIO_NUM": 32, "GPIO_ALT": 0xFC, "GPIO_PU": 0x400000C4},
    },
    "b": {
        "parameters": {"GPIO_NUM": 20, "INIT_ALT": 0, "INIT_PU": 0},
        "rdl": {"GPIO_NUM": 20, "PU_RESET": 0, "ALT_RESET": 0},
        "env": {"GPIO_NUM": 20, "GPIO_ALT": 0, "GPIO_PU": 0},
    },
}

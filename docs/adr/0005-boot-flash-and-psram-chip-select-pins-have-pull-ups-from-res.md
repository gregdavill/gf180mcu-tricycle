# 0005. Boot flash and PSRAM chip-select pins have pull-ups from reset

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

GPIO A 2-7 (PSM1 pins 0-5, the boot flash) start in ALT mode.

## Decision

Pull-ups from reset are on the flash's CS, WP# and HOLD# (GPIO A2, A6, A7) and on the PSRAM's CS (A30), so the lines are high until their PSM drives them.

## Consequences

Moving the flash or PSRAM pins needs the reset pull-up set moved with them.

## Source

src/chip_core.sv (gpio u_gpio_a configuration)

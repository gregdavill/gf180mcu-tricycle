# 0009. Alternate-function inputs read idle-high when the pin is not in ALT mode

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Gpio alt_in is 0 when a pin is not in ALT mode.

## Decision

UART RX = alt_in[1] | !alt[1]; I2C SCL and SDA likewise, so the idle level is high while the pin is not the peripheral's.

## Consequences

A peripheral on an ALT pin that idles low would need a different mask.

## Source

src/chip_core.sv (uart_rxd, i2c_scl_i, i2c_sda_i)

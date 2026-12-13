# 0033. I2C bus-busy flag is updated with if statements, not a conditional expression

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Bbusy is cleared by a W1C write, set by bus_start and cleared by bus_stop, which are derived from the synchronised lines scl_s, sda_s. In RTL simulation these lines can be X (for example before the pins are driven).

## Decision

The three updates are written as separate if / else if statements. An X in the condition makes an if statement skip its body, so bbusy keeps its value; a conditional expression or a case would propagate the X into bbusy.

## Consequences

Rewriting these lines as an expression or a case statement makes bbusy go X in simulation when a line is X, and a START then waits on an X bus.

## Source

src/i2c/i2c.sv (bbusy update in the main always_ff)

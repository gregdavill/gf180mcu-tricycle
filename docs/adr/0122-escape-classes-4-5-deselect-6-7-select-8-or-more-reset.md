# 0122. Escape classes: 4-5 deselect, 6-7 select, 8 or more reset

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The class boundaries and the activation code are in the TRM debug section. The package constants are the only definition in the RTL.

## Decision

ESC_DESEL = 4, ESC_SEL = 6, ESC_RST = 8; fewer than ESC_DESEL edges is no escape. The activation code ACT_OSCAN1 is 12 bits, first bit in [0]: OAC 1100 (OScan1, two wires), EC 1000, CP 0000, each LSB first. The slots of one OScan1 bit are SLOT_TDI (host drives nTDI), SLOT_TMS (host drives TMS) and SLOT_TDO (bridge drives TDO, TCK pulses).

## Consequences

The values must agree with the TRM tables and with any testbench that sends escapes.

## Source

Src/cjtag/cjtag_pkg.sv (ESC_DESEL, ESC_SEL, ESC_RST, ACT_OSCAN1)

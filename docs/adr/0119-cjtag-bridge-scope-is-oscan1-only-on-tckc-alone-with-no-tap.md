# 0119. cJTAG bridge scope is OScan1 only, on TCKC alone, with no TAP.7 controller

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

IEEE 1149.7 defines many more features than the chip needs. The bridge must put a two-pin TCKC/TMSC port in front of one unchanged IEEE 1149.1 TAP.

## Decision

The bridge is a basic adapter. It implements escapes, the OScan1 activation and the OScan1 scan format only. There is no TAP.7 controller: no zero-bit scans, no commands, no other scan formats, no multi-drop addressing (one TAP per TCKC/TMSC pair). The TAP behind it is unchanged. The bridge runs on TCKC alone (plus TMSC edges inside cjtag_esc); no other clock is needed.

## Consequences

An adapter that uses any other 1149.7 feature does not work. Adding one means adding a state to cjtag_bridge, not changing the TAP.

## Source

Src/cjtag/cjtag_bridge.sv (cjtag_bridge)

# 0062. The cocotb MBIST driver comes from gf180-sram-mbist and is maintained here with the harness

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Cocotb/mbist.py was copied from the gf180-sram-mbist project, file tb/mbist.py, commit 365a3f4. Three timing and ordering details in it are not visible from the code: TDO is sampled at the rising edge but changed on the previous falling edge; after the MBIST_CLK data register write (run the MBIST clock roots from TCK) the root clock switch needs 8 idle TCK cycles to settle; in a 1500 chain the wrapper nearest TDO holds the first bits shifted, and wrappers[0] is nearest TDI (its bits shift in last).

## Decision

Since 2026-12-13 the file is maintained in this repository together with the harness RTL (src/mbist); gf180-sram-mbist commit 365a3f4 is its origin, not a source to re-copy from. TDO is read after the falling-edge update. MBIST_CLK is followed by idle(8). Chain._scan places the offsets from the last wrapper backwards.

## Consequences

Fewer than 8 idle cycles after MBIST_CLK risks scanning while the clock root is still switching. Reversing the offset order mixes up the wrapper data.

## Source

cocotb/mbist.py (module header; Jtag.tick TDO sampling; Jtag MBIST_CLK step; Chain._scan)

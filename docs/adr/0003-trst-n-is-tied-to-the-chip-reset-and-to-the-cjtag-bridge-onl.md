# 0003. trst_n is tied to the chip reset and to the cJTAG bridge online state

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The SRAMs must come up in functional mode after power-on.

## Decision

Trst_n is low from the chip reset until the cJTAG bridge goes online, and after a reset escape, so the TAP sits in Test-Logic-Reset and the SRAM harnesses are in functional mode. WRCK is TCK. WRSTN is low in Test-Logic-Reset and while trst_n is low.

## Consequences

Trst_n must also be driven by the chip power-on reset; otherwise an MBIST harness could power up in test mode.

## Source

src/chip_core.sv (u_cjtag, jtag_trst_n); src/jtag/jtag_tap.sv (WRCK, WRSTN, trst_n)

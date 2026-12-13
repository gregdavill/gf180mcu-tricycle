# 0049. cJTAG TCKC and TMSC are separate asynchronous clocks, TMSC defined on the escape counters

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The top two bidir pads (52, 53) are TCKC and TMSC (see chip_core). TCKC is its own clock, asynchronous to the core clock; the bridge gates it into the TAP's TCK (the clock propagates through the latch + AND). TMSC is data to TCKC (sampled on the rising edge; the bridge drives it from the falling edge in the TDO slot) and the clock of the escape edge counters, asynchronous to TCKC (the TCKC-side snapshot flops are their synchronisers).

## Decision

TCKC period 100 ns (10 MHz). The tmsc clock is created on the pad, then the clock pins it reaches are collected (all_registers -clock tmsc_pad -clock_pins), the pad clock is deleted and tmsc is created on those counters' clock pins. A clock left on the pad would stop the input delay on that pad at the pad, leaving TMSC as data untimed. Clock groups: {clk and the QSPI SCK clocks}, {tckc}, {tmsc} are asynchronous. JTAG I/O delay is 20 percent of the TCKC period on pad 53 (input delay against tckc rising, output delay against tckc falling).

## Consequences

Changing the TCKC rate changes the JTAG timing budget and the TRM figure (10 MHz). The tmsc definition depends on the counters being the only flops clocked by TMSC.

## Source

librelane/chip_top.sdc (tckc, tmsc, tmsc_pad, jtag_tckc_period, set_clock_groups), src/cjtag

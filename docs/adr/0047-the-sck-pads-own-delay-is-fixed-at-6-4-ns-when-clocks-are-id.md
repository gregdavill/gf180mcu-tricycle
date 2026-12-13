# 0047. The SCK pads' own delay is fixed at 6.4 ns when clocks are ideal

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

With ideal clocks the SCK pads' own delay (io_cell flop, XOR, pad) is not propagated.

## Decision

Set_clock_latency -source 6.4 on the QSPI generated clocks, the post-route value, as the data pads have it.

## Consequences

The 6.4 ns value must follow the post-route latency of the SCK path if the io_cell or pad changes.

## Source

librelane/chip_top.sdc (OPENLANE_SDC_IDEAL_CLOCKS branch)

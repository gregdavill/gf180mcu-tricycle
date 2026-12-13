# 0048. rst_n_PAD is constrained as an asynchronous input with a bounded input delay

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Rst_n_PAD clears the reset synchroniser in chip_core asynchronously (recovery/removal against clk); its release is synchronised there.

## Decision

Min input delay 0, max input delay IO_DELAY_CONSTRAINT percent of the period; this only bounds the pad and routing.

## Consequences

Recovery and removal are checked against clk at the synchroniser flops.

## Source

librelane/chip_top.sdc (clk_core_input_ports)

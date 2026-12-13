# 0111. The PSM pin port and unused ports of the generic PSM

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Pin_o_rise, pin_o_fall and pin_oe go to the io_cell D inputs, where they are registered at the next rising edge. pin_i_rise and pin_i_fall come from the io_cell input flops.

## Decision

Pin_raw and clk_ext are not used: the state machine runs on clk (psm_clk_o = clk) and the pin restart is synchronous. They are tied off internally and are not connected in this chip.

## Consequences

An asynchronous pin restart or a separate PSM clock needs these ports (see the RST_ASYNC TODO).

## Source

Src/psm/psm.sv (pin_o_*, pin_i_*, pin_raw, clk_ext, psm_clk_o)

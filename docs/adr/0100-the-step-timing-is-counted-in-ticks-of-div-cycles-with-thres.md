# 0100. The step timing is counted in ticks of DIV cycles, with thresholds registered

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

A step has nt = (1 + DLY) ticks of T = DIV cycles (WAIT: one cycle, then DLY ticks) at position (tick k, cycle j). R drives the first half of the step's 2L half cycles, F the second. For even nt the halves split at a tick boundary, for odd nt in the middle tick m = nt / 2 at cycle T / 2 (odd T: through the ODDR in the io_cell). The thresholds are T-1 (t_m1), ceil(T/2) (t_a), floor(T/2) (t_b), floor((T-1)/2) (t_c). halves() returns {R in the first half, R in the second half, last cycle}. kq is the tick within the step, jq the cycle within the tick, pre_q is the WAIT cycle before the delay ticks, steps_q the SHIFT steps left after the current one, wait_armed_q that a WAIT edge has seen the opposite level, irq_set_q (IRQ wait) that the flag was set.

## Decision

The four thresholds are registers: DIV only changes while the PSM is halted (CLKCTRL is locked), a cycle or more before EN, so they are stable when a step runs and the compare does not include the subtractions.

## Consequences

DIV must not change while EN = 1 or BUSY = 1 (the register lock enforces it). A change of the step model must be made in halves(), in the t_* definitions and in the reference model together.

## Source

Src/psm/psm_core.sv (t_m1, t_a, t_b, t_c, kq, jq, pre_q, dly_q, wait_q, c_k, c_j), src/psm/psm_pkg.sv (halves)

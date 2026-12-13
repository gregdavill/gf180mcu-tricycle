# 0102. In-flight IN samples are queued in a 4-stage delay line, and stage 0's control is prepared a cycle ahead

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

An IN step's first sample is at mid-step + IN_DLY half cycles, the second (DDR) at the end of the step + IN_DLY. The sample at half-cycle edge e is in the io_cell i_rise (e even) or i_fall (e odd) output during cycle ceil(e / 2); that is the cycle in which the core shifts it into the ISR. The step's samples are queued in its first cycle with F in the second half (mid-step is in that cycle) and in its last cycle, with a delay of 1 + ceil((first + IN_DLY) / 2) and 2 + ceil(IN_DLY / 2) cycles.

## Decision

The line has 4 stages with an i_fall and an i_rise slot each. It holds what to do with a sample (destination, width, X for IN from X), not pin data. Stage 0 is resolved in this cycle, i_fall sample first; at most one sample per slot, as samples are on distinct half-cycle edges. The ISR counts and autopush decisions of stage 0 (ap*, cnt*) come from a register (ctl_q) loaded in the cycle before, so the core's decision starts from flops. They are computed from the ISR count after that cycle's samples. A sample is queued straight into stage 0 only as the first sample of a step's later cycle with IN_DLY = 0 (delay 1, i_rise slot), so stage 0 is known without waiting for this cycle's stall decision. The control is computed for both cases of decide and for a clear and selected at the register, so decide and clear are not at the head of smp_ctrl. Without a decision the ISR count changes only by EXEC, which clears the line.

## Consequences

An instruction that changes the ISR count (PUSH, MOV ISR) stalls while samples are pending (the pending output); a restart or an EXEC while halted clears the line. Changing the maximum IN_DLY (2 bits, 0-3) or the stage count needs the delay formulas redone.

## Source

Src/psm/psm_in_line.sv (lf_*/lr_* stages, sreq_*, ins_r0, ctl_q, pending), src/psm/psm_core.sv (u_in_line, pin_i_*), src/psm/psm_pin_in.sv

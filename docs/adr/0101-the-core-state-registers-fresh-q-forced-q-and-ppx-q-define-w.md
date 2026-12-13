# 0101. The core state registers fresh_q, forced_q and ppx_q define when an instruction begins

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Cur_v_q = an instruction has begun and is not done; cur_forced_q = it is the EXEC word.

## Decision

Fresh_q = xmode || !cur_v_q (an instruction begins now); forced_q = xmode || (cur_v_q ? cur_forced_q : exec_v) (the EXEC word is the instruction); instr_q = forced_q ? the EXEC word : ir; ppx_q = a stalled autopush word is pending and the cycle is not an EXEC while halted. xmode_e_q is a copy of xmode for the execution logic. All are registered from the next state (see the first ADR).

## Consequences

Keep the formulas in step with the next-state logic (nx_cur_v, forced_d); a mismatch executes the wrong word after an EXEC.

## Source

Src/psm/psm_core.sv (cur_v_q, cur_forced_q, fresh_q, forced_q, instr_q, ppx_q, xmode_e_q)

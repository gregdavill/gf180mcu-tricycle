# 0097. psm_sel makes the final selects for the fetch address and the pin drive from its own flops

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Psm_core selects the execution result or the hold into its next-state registers by whether the state machine decides. The values that go on into the fetch (psm_fetch) and into the pins (psm_pin_out) need the same selects.

## Decision

These selects are made in psm_sel, from flops of its own (sa_q = decide, sb_q = decide || EXEC while halted, loaded from decide_next and xmode_next, i.e. from the next EN, STEP and EXEC_V) and from conditions that do not depend on the decision. In a module of its own the select stays the last gate before the fetch and the pins, and these two flops drive only this logic.

## Consequences

Sa_q/sb_q must stay in step with decide in psm_core.

## Source

Src/psm/psm_sel.sv (sa_q, sb_q, inst, cdn, nxt, rst_now), src/psm/psm_core.sv (u_sel)

# 0096. The PSM core decides once per cycle in a fixed order, and the resolve and the instruction execution are computed every cycle

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Each cycle the core makes one decision for the next cycle at the pads. Its outputs (next state, TX FIFO pop, RX write, io_cell D inputs) are registered at the next rising edge. The decision mirrors the reference model (src/psm/tools/psm/sim.py, Psm._decide) in two parts. Resolve: (1) a stalled autopush word (push_pending) is written if RX has room; (2) the IN samples due this cycle are shifted into the ISR, with autopush. Instruction: (3) pin restart; (4) a step in progress counts down; (5) otherwise the instruction at PC (or a forced EXEC word) begins, is checked for a stall, and starts a step. The IN samples of a cycle are taken in the order i_fall sample first, then i_rise sample. The instruction's execution reads registers, the resolve results (r_*) and xmode only. The conditions that do not depend on the decision (pin restart prst, a step's countdown cycle c_*, begin_ok = the instruction may begin: no bubble, legal opcode; pr_push = a pin restart would push the ISR) are likewise computed from registers.

## Decision

The resolve (r_*) and the execution (e_*) are computed every cycle as if the state machine decides. The signal decide (EN or STEP, and not xmode) and the steps 3-4 only select between the resolve/execution results and "hold" at the end (d_* selects, the n_* block), so they are not at the head of the decision logic. Under xmode (EXEC while halted) the resolve resolves nothing and r_* is the hold: its inputs (the IN sample valids from psm_in_line, ppx_q for the stalled autopush word) are registered with !xmode, so xmode itself is not in them. The instruction word instr_q is selected before its register (forced_d ? exec_word_next : ir_next), so the execution starts from a flop; fresh_q, forced_q and instr_q are all registered from the next state (fresh = no instruction begun, or EXEC while halted; forced = the EXEC word is used).

## Consequences

Keep decide and the stall/restart conditions out of the early part of the logic when editing. Every input the resolve uses must be registered with !xmode or the hold case breaks. Any change to the order of steps 1-5 must be made in the reference model (tools/psm/sim.py) as well, and tb/psm_*_test.py compare against it.

## Source

Src/psm/psm_core.sv (psm_core, resolve block r_*, execution block e_*, decision block n_*, d_*/h_* selects, psm_sel)

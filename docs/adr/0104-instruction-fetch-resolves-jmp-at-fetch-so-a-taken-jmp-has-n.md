# 0104. Instruction fetch resolves JMP at fetch, so a taken JMP has no penalty

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The decision runs from ir, which holds imem[PC]. pc_n (pc_next) is PC after this edge. ir follows it: from q2 if the address presented at the last edge was pc_n, from start_ir on a restart; otherwise ir is invalid for one cycle and the core stalls a bubble while the word is read. An IMEM write to that word and a one-cycle MOV PC (mov_pc) also leave ir invalid.

## Decision

The address presented to IMEM now is the successor of the instruction at pc_n, or pc_n itself while ir is not valid. For a JMP the successor is resolved from the state the JMP will see, the next state of this cycle's decision (fw_x, fw_y, fw_ocnt, fw_txe, fw_rxf, fw_pin). So a JMP has no penalty. JMP PIN tests the pin sample of the cycle before it executes (jpin = registered fw_pin). JMP RXF tests RX full at the start of its cycle (fw_rxf = !rx_lt[0]). While halted, the IMEM reads START into start_ir (valid flag start_v_q), so a restart executes it in the next cycle.

## Consequences

A JMP condition added to the ISA must be added in both psm_fetch (take) and the execution in psm_core (OP_JMP case) using the same state. A write of the bus to the word at PC or START must invalidate ir/start_ir (done by imem_we/imem_wa compare). The MOV PC bubble is the one-cycle-step jump penalty in the TRM.

## Source

Src/psm/psm_fetch.sv (ir_q, ir_v_q, start_ir_q, imem_a2, take, nxt), src/psm/psm_core.sv (jpin, fw_* inputs, JMP PIN and JMP RXF cases)

# 0116. Clock gating is a latch plus AND; the clock switch is one gate per branch plus an OR

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The gf180mcu_as_sc_mcu7t3v3 library (3.3 V, like the SRAM macros) has no clock mux, no integrated clock-gate cell and no synchroniser cell.

## Decision

With GF180_CELLS defined the cells are library cells (dlxtn latch transparent while clk is low, and2, or2; keep them dont_touch in P&R); otherwise behavioural models with the same function. gclk = clk & latch(en | te). STA needs a clock-gating setup/hold check on the and2's latch input. mbist_clkmux: clk_a is selected when sel = 0, clk_b when sel = 1; sel may be asynchronous to both. Each side synchronises its request (2 flops, which also waits for the other side to be off) and drives its clock gate; a_on / b_on (falling-edge flops, the same state as the gate latch) tell the other side that this branch has stopped. Both clocks must run while sel changes. ce_a / ce_b gate the selected clock cycle by cycle (synchronous to their own clock) and are folded into the same gate, so the SRAM clock enable costs no extra cell. Used at a clock root and on SRAM port 2 when it has its own functional clock. CDC primitives (mbist_sync, mbist_rst_sync, mbist_req_sync) are plain reset flops: keep each chain together in placement and mark the first stage as a synchroniser (false path / max delay into it). mbist_req_sync: the source flips req_tgl once per request and holds its bundled data static; the destination raises pulse for one cycle when it accepts (accept = 1), ack_tgl follows req_tgl once accepted, and req_tgl ^ ack is "request pending". discard acknowledges without a pulse.

## Consequences

P&R and STA constraints must cover the latch/AND gates and the first synchroniser stages. If the clocks stop while sel changes, the switch does not complete.

## Source

Src/mbist/mbist_icg.sv, src/mbist/mbist_clkor.sv, src/mbist/mbist_clkmux.sv, src/mbist/mbist_sync.sv, src/mbist/mbist_rst_sync.sv, src/mbist/mbist_req_sync.sv

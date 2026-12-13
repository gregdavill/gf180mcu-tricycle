# 0113. The march engine is not pipelined, and q2 is registered once before the compare

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The SRAM macro gives q1 from the access edge (the new word after a write) and q2 from the falling edge after the read. A failure must be reported with the failing position.

## Decision

One op at a time, so the counters (elem, opi, addr) always name the op in progress and a stop on failure leaves them pointing at the failing op. ACC drives the SRAM pins from the counters; sram_ce = 1 only in ACC, so the clock edge at the end of the cycle is exactly one access and a write is complete at that edge (1 cycle per write). WAIT exists only when port 2 is checked: mbist_r1w registers the macro's falling-edge q2 into q2_r on the rising edge after the read, so it is valid one cycle later. CMP compares q1 (which has shown the word since the read edge) and q2_r at the end of the cycle. sram_ce = 0 outside ACC, so the wait states cause no extra access. A read takes 2 cycles, 3 when port 2 is checked. Registering q2 makes the compare a full-cycle path. In MBIST mode s_clk2 is clk, so the read is launched and captured by clk.

## Consequences

Pipelining the engine would break the stop-on-failure position. The cycle counts (10N/22N tables in the TRM) follow the state sequence.

## Source

Src/mbist/mbist_engine.sv (states ACC, WAIT, CMP), src/mbist/mbist_r1w.sv (q2_r)

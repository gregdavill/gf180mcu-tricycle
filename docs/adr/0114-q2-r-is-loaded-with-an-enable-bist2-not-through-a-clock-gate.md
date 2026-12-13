# 0114. q2_r is loaded with an enable (bist2), not through a clock gate

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The 3.3 V library has no ICG cell. q2_r must not change on functional reads on port 2.

## Decision

Always_ff @(posedge clk) if (bist2) q2_r <= s_q2: a clock enable holds q2_r in functional mode. Also, s_ce2/s_a2 follow bist2 directly: b_ce is 0 whenever the engine is not running, so the enable can follow the select while port 2 changes clocks.

## Consequences

Replacing it with a gated clock needs a latch+AND gate (mbist_icg) and its clock-gating check. b_ce must stay 0 while the engine is idle.

## Source

Src/mbist/mbist_r1w.sv (q2_r, bist2)

# 0013. Crossbar arbitration keeps the last owner per window

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Round-robin per window, with a bounded wait for a waiting master.

## Decision

The owner flops keep the last master granted after the window is released (a busy flag marks it owned); the next grant goes to the first requester after it in master order, wrapping. A waiting master is granted within N-1 accesses of that window by others. The pointer is the existing owner register, so the cost is one busy flop per present window. A single global pointer would cost only N flops, but grants in other windows move it, so a master waiting on a contended window could be passed over without bound. The lanes are plain AND-OR muxes on the owner flops, gated by busy.

## Consequences

Replacing it with a global pointer loses the starvation bound.

## Source

src/sbus/sbus_xbar.sv (owner, busy, grant logic)

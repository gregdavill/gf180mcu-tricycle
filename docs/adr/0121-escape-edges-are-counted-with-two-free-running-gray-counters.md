# 0121. Escape edges are counted with two free-running Gray counters clocked by TMSC

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

TMSC edges while TCKC is high must be counted, but TMSC and TCKC are asynchronous to each other, and an edge at a TCKC edge may fall in either phase (the host moves TMSC as TCKC falls; the bridge starts or stops driving TDO there).

## Decision

Two Gray counters, one on the TMSC rising edge (gr) and one on the falling edge (gf), run freely and are never cleared (only the asynchronous rst_n clears them), so no reset path races TCKC. TCKC takes a snapshot of both at its rising edge (r0, f0) and at its falling edge (r1, f1). The number of edges in a high phase is the sum of the two differences, each modulo 2**ESC_W (span). edges comes from the falling-edge snapshot, for the logic at the rising edge; the snapshot is the synchroniser and has half a TCKC period to settle. edges_live comes from the live counters against the rising-edge snapshot, for the logic at the falling edge. Each counter wraps at 2**ESC_W edges, so up to 2 * (2**ESC_W - 1) edges per high phase are counted. An edge exactly at a TCKC edge makes the count wrong by at most one; a count off by one only moves the boundary between adjacent classes and fewer than four edges is no escape. The Gray code makes a snapshot taken during a counter change read either the old or the new count.

## Consequences

ESC_W must keep 2**ESC_W above the largest escape class threshold (ESC_RST = 8 or more) with margin. The half-period settle time of edges is part of the timing constraints of the TMSC to snapshot paths. Using binary counters or clearing the counters per phase would reintroduce metastable multi-bit snapshots or a reset race.

## Source

Src/cjtag/cjtag_esc.sv (cjtag_esc: gr, gf, r0/f0, r1/f1, edges, edges_live, span)

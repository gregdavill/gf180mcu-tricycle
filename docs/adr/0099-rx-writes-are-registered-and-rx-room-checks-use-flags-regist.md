# 0099. RX writes are registered, and RX room checks use flags registered one cycle ahead

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

A push loads rxw, which is written to the RX FIFO at the next rising edge. A stalled autopush word (RX full) is also held in rxw (rxw_pp = pending push) and is not counted in the RX level until it is written. One RX word can be written per cycle. Pushes in a cycle are counted in r_rxk (words pushed so far, 0 to 2). The registered write of the previous push goes out at this edge, unless it is a stalled word (r_rxw_v = rxw_v_q && rxw_pp_q). rxc0 = rx_used + (rxw_v_q && !rxw_pp_q) is the RX word count at the start of the cycle.

## Decision

A second push in the same cycle is dropped and sets RX_OVERRUN (documented in the source repo's docs/rtl.md, not in this repository). RX full checks use rx_lt[k] = (count at the start of the cycle < DEPTH - k) for the k words pushed so far, k = 0..2, registered. They are computed one cycle ahead: u_lt[s+1] = (rx_used < DEPTH - s) for every offset s = k + push + write - pop (-1..4) is compared in psm_core against the level now, and psm_sel selects the index ix = 1 + push + term - rx_pop (push = write in flight or flush push; term = the registered write loaded now unless a stalled autopush word), so the late push, write and pop only select. After an RX flush the level is zero and rx_depth_lt[k] = (0 < DEPTH - k) is used. JMP RXF uses !rx_lt[0], the room at the start of the cycle.

## Consequences

The comparison width of u_lt (s from -1 to 4) is tied to the number of pushes, writes and pops that can occur in one cycle; changing any of them needs a new range.

## Source

Src/psm/psm_core.sv (rxw_q, rxw_v_q, rxw_pp_q, rxc0, rx_lt, r_rxk, u_lt, rx_depth_lt), src/psm/psm_sel.sv (f_rx_lt, ix), src/psm/psm_fifo.sv

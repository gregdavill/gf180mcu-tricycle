# 0042. PSM memory programs: CS and Y state, and the SEQ entry

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

After a memory access CS stays low so a sequential (SEQ) access runs only its data phase. The idle loop in `csl` counts Y down (2 clocks a turn) and releases CS when Y runs out (IDLE turns: 1023, about 40 us at 50 MHz for the flash; 100, about 4 us for the PSRAM, which bounds CS low to the PSRAM's tCEM together with the bridge's CS_MAX that limits a run of sequential accesses). The bridge sets SEQ from its own state, so it can arrive after the program has released CS.

## Decision

Y = 0 whenever CS is high. `csh` (CS high, Y = 0) and `hold` (CS as it is after a command, Y = 0, then `pull`) set Y to 0; `cmd_end` sets Y to 0 after a command; the `*_seq` entries start with `jmp !y <full entry>`, so a SEQ request that finds Y = 0 (CS was released) runs the full transaction instead of the data phase. `wdrop` (flash only: the write request is dropped, with its data word, because the flash is programmed with bridge commands) takes the data word and leaves CS and Y as they were: Y = 0 goes to `csh`, otherwise back to `csl`.

## Consequences

Any new state that leaves CS high must also set Y = 0, and any state that leaves CS low after a access must set Y to IDLE, or a SEQ access runs its data phase on a released chip. IDLE and the bridge CS_MAX together must keep CS low shorter than tCEM for the PSRAM (the spec calculation: CS_MAX + 25 + 2 x IDLE clocks, 355 clocks = 7.1 us with IDLE = 100 and CS_MAX = 128, below 8 us).

## Source

fw/psm/flash.s, fw/psm/psram.s (csh, hold, csl, rd_seq, wr*_seq, wdrop, cmd_end)

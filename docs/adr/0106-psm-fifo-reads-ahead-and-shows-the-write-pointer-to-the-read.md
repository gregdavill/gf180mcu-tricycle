# 0106. psm_fifo reads ahead and shows the write pointer to the reader one cycle late

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Both sides run on clk, binary pointers with a wrap bit, all DEPTH words usable.

## Decision

A2 of the RAM = the read pointer after this cycle's pop (look-ahead), so after a pop the new head is in q2 in the next cycle. The reader sees the write pointer one cycle late (wlag): a word written at edge n is readable from edge n+1, when a2 has been sampled after the write. So the head never comes from a read of the word being written. Ports: used = words stored (for the writer's full check and levels); used_next = used after this edge; avail = words the reader can pop (head valid when avail != 0); empty0/empty1 = avail after this edge is 0 without / with a pop at this edge: the reader selects with its pop, so the pop is not in the pointer compares.

## Consequences

A FIFO word is usable by the reader one cycle later than by the TRM-visible TX level (the TRM timing example shows the PULL taking the word two cycles after the push). empty0/empty1 feed the core's JMP txe and the fetch (fw_txe).

## Source

Src/psm/psm_fifo.sv (wptr, wlag, rptr, rnext, used, used_next, avail, empty0, empty1)

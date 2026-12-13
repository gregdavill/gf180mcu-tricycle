# 0080. Serial bus randomised testbench: fairness bound and master model

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

NM masters (5, as the chip: 3 cores, the DMA, the debug module) drive the crossbar and sbus_port targets: register windows 0 and 3 and memory window 1 (long address; its memory checks that the upper address bits arrive) in front of memories with random ack latency; register window 1 and memory window 0 are empty. Window 3 keeps only 16 data bits (DW = 16). Each master reads and writes its own words with random byte selects, checked against a shadow copy. Accesses to the empty window, to a window of the other kind, outside both regions and to word 15 of window 0 (its target answers with an error response) must end with wb_err instead of wb_ack. Each master's data is a 32-bit shift register standing in for SERV's bufreg2: store data is shifted out, load data shifted in. A buffered peripheral collects the write data from the frame and holds the read data from the ack. When all masters hammer register window 0 back to back, each must get an equal share of its grants (round robin) and wait at most NM - 1 accesses by others.

## Decision

The fairness check bound is NM - 1 foreign grants of window 0.

## Consequences

A change of arbitration scheme or master count must update the bound and the NM constant.

## Source

tb/sbus_tb.sv (master data register, fairness counters), tb/mem_periph.sv (buffered peripheral)

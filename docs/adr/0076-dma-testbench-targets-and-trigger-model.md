# 0076. DMA testbench targets and trigger model

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

The test drives the DMA's master port on the serial bus crossbar with memory targets and its register port from a testbench bus driver. Targets: register window 10 (256 words), memory window 16 (256 words, long address frame), register window 3 (slow target: 40 clks before its ack; a read of word 0 clears trigger 1 and a write of word 1 clears trigger 2, like UART DATA), register window 5 (every access gets an error response). Window 12 has no target (crossbar error). The memories honour the byte selects of a write (like GRAM). Trigger 1 is set again 30 clks after a read of window 3 word 0 (a receiver); trigger 2 is set again 30 clks after a write of word 1 (a transmitter). Both channels at once must interleave their words (round robin). A byte transfer to a fixed register is a transmitter (sel 0001, data in [7:0]); from one it is a receiver into consecutive bytes. Misaligned SRC/DST give no frame and ERR with ALGN; ERRW names the side. A byte channel and a word channel can run at once.

## Decision

These models define the expected frames: {we, sel} of each access and {sel, data} of each write to word 1 are recorded and compared.

## Consequences

Changing the trigger clear-on-access behaviour or the window map invalidates the trigger tests.

## Source

tb/tb_mem.sv (memory model), tb/dma_tb.sv ( trigger targets, trigger re-arm process, round-robin word order)

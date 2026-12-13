# 0108. The PSM register window acks combinationally and its memory window has a header mode

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The register window is a word bus. A request is held until ack; the access takes effect at the edge where req and ack are both high. ack is combinational: TXF waits for room, RXF for data, an IMEM read takes two cycles (port 2 address, then q2), DBG reads wait while BUSY, everything else acks at once. Registers are written as whole words (byte selects are not used). The memory window (WITH_MEMWIN; not used in this chip, both PSMs have WITH_MEMWIN = 0, and MEMCTRL.MODE has no function) in MODE 0 aliases every write to a TX push and every read to an RX pop; in MODE 1 each access becomes a header word {WE, 0, SEL, ADDR[23:0]} (and the data word for a write) in TX, and a read returns the next RX word. Both need the bus to own the FIFOs (STREAM.TX_SRC = RX_SNK = 0). The register window has priority on the FIFO ports.

## Decision

The next EN and EXEC_V are computed in en_d and exec_v_d so that xmode_q (the core's EXEC-while-halted select) comes from a flop of its own, and the core receives exec_v_next, xmode_next, decide_next and exec_word_next as next-state values.

## Consequences

A sub-word access to the register window is treated as a whole word. Do not change ack timing of IMEM reads (two cycles) without psm_sbus's bounded wait and the fetch's rd_ok logic in mind.

## Source

Src/psm/psm_regs.sv (reg_ack, imrd_q, g_memwin, mw_hdr_q, xmode_q, en_d, exec_v_d)

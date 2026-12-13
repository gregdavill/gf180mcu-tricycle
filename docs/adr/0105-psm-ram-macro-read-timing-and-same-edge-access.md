# 0105. psm_ram: macro read timing and same-edge access

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

IMEM and both FIFOs use this module with 1 write port (port 1) and 1 read port (port 2), 32-bit words. MACRO = 1 is R1W8T_Block_<DEPTH>x32 (8 to 128 words): a2 is sampled at the rising edge, q2 follows after the macro's clk-to-q (self-timed, within the clock's high phase) and holds until the next read; port 1 is write only (q1 is not used). With FPGA defined an inferred RAM is used with q2 registered at the edge. MACRO = 0 is a flop array (small FIFOs): a2 is registered at the rising edge and q2 is a read mux after it.

## Decision

In every case the word at a2 sampled at edge n is in q2 before edge n+1. A port 2 read of the word that port 1 writes at the same edge is undefined; the FIFOs and the fetch never use it.

## Consequences

Any new user of psm_ram must not read an address in the cycle it is written. psm_fifo's wlag and psm_fetch's rd_ok/we_q checks exist for this.

## Source

Src/psm/psm_ram.sv (g_macro, g_flops, FPGA branch)

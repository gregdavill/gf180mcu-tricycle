# 0019. Debug module moves registers bit-serially through the hart SRAM byte port

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The debug module serves the SERV harts in the core clock domain. The per-hart side is src/servile/servile_dbg.sv: it halts the hart at an instruction fetch and can make it execute an injected instruction. Everything else is in the DM, bit serial where it can be, in the spirit of SERV. x1-x31, mscratch, mtvec, mepc and mtval live in the register file at the top of the hart's SRAM. That SRAM byte port (proc_wrapper i_cm_*) is shared with COREMEM; the DM has it while cm_req, and read data is for the previous cycle's address. The hart's last register file writes land a few cycles after it halts.

## Decision

Abstract register access moves a register a byte at a time between the SRAM byte port and an 8-bit buffer, and a bit at a time between the buffer and data0, which is a shift register. The SRAM address is ~{slot, byte}. A read is: address, capture, then 8 shifts per byte into data0 from the top. A write rotates data0 into the buffer a bit at a time, then writes the byte; data0 is back to its value after 32 shifts. The sequencer waits a few cycles after the hart halts ("settled") before it touches the SRAM. dcsr, tselect, tdata1, tdata2, tinfo and tcontrol are in the hart and move a bit at a time between data0 and the hart (hart_csr_*, LSB first, 32 cycles; data0[0] goes out and the read bit comes in at the top, so a write rotates data0 back to its value; the hart applies the WARL rules). misa and mhartid are constants. Other CSRs give cmderr 3 and the debugger uses csrr/csrw in the program buffer. There is one data register and no abstract memory access: memory goes through the program buffer, with the hart's own loads and stores and the same view as the hart. aarpostincrement applies to x1-x31 only.

## Consequences

The byte-port sharing with COREMEM needs the hold protocol described in the COREMEM ADR. Any change to the register file layout, the SRAM address form or the settle delay changes the abstract register path. The 32-cycle CSR transfer is tied to the hart_csr_* handshake in servile_dbg.sv.

## Source

src/debug/dbg_dm.sv (dbg_dm; abstract command sequencer, SRAM byte port, hart_csr_*)

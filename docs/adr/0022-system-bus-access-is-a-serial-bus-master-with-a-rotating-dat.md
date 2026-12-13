# 0022. System bus access is a serial bus master with a rotating data register

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Sbcs, sbaddress0 and sbdata0 (Debug Specification 1.0 section 3.10) are a serial bus master on the crossbar, one more master after the DMA (s_dbg in sbus_xbar). It reaches every crossbar window while harts run, are halted or are held in reset: boot ROM, GRAM, COREMEM, peripherals and the flash and PSRAM windows through the PSM bridges. The core-local region 0xC000_0000 (each core's own CLIC) is not a crossbar window and gives sberror 2, as does any address outside 0x4000_0000-0x4000_FFFF and 0x8000_0000-0x8FFF_FFFF.

## Decision

Sbcs reports sbversion 1, sbasize 32, sbaccess8/16/32. Reads are whole-word frames (sel 0xF) and the byte or halfword is taken from its lane. Writes send the selected bytes (sel) with the data repeated in every lane. sberror: 2 no target in the window (crossbar err) or address outside the regions; 3 misaligned; 4 sbaccess not 0-2; 7 an error response from the target (a PSM window that timed out or is disabled) or the system bus in reset (ndmreset, watchdog). The frame is as sbus_master: {we, sel, adr[A+1:2]} then the write data, LSB first. The header bits come from sbaddress0 through a mux on the beat count; sbdata0 rotates through the write data beats (back after 32) and shifts in the read response, then rotates to bring the byte or halfword lane down to bit 0 (rotation count 0, 8, 16 or 24). sbaddress0 stays parallel, readable while busy; autoincrement adds the access size after a successful access. An access starts on a sbaddress0 write (sbreadonaddr) or sbdata0 read (sbreadondata) for reads, on a sbdata0 write for writes; checks are made at the start on the address the access uses. Frames from this master are flagged by the crossbar so that MAILBOX SEM[k] reads do not take the semaphore and UART DATA reads do not clear RXV. Accesses continue while dmactive is 0 because a frame cannot be cut off; the registers return to reset values when dmactive is written 0. A read response cut short is an error.

## Consequences

Only the PSM windows can hold off their ack, and they answer with an error after 4095 clks, which is why no timeout exists here. The s_dbg flag in sbus_xbar and the target-side no-side-effect behaviour must stay in step.

## Source

src/debug/dbg_sba.sv (dbg_sba; sbcs, sbaddress0, sbdata0), src/debug/dbg_dm.sv

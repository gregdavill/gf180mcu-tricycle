# 0025. COREMEM steps through SRAM bytes and replays when the debug module takes the port

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

COREMEM is a 4 KB window onto every core's 512 B SRAM, for loading cores while held in reset (SYSCTL RUN = 0); core k is at offset k * 0x200. An access to a core not in reset (core_held: RUN = 0 holds it once its bus access ends, src/core/proc_wrapper.sv) or one that does not exist completes without effect (reads return 0). The SRAMs are byte wide. The SRAM read data (cm_rdat) is valid in the cycle after the address and holds until the next read, which changes it only after the clock edge that also captures it. The debug module shares the byte port.

## Decision

The bytes are written and read one at a time after the frame: write data is buffered as it arrives, read data is assembled in dat_o and sent with the response. A write steps through all four bytes, one cycle each, writing only the enabled bytes. A read is pipelined: each cycle gives the address of byte k+1 while capturing byte k, so it takes five cycles (four addresses, the last byte is captured in the fifth). While the debug module uses the byte port (hold), the read steps back to the first byte not yet captured and gives its address again afterwards, and does not take the byte read last cycle.

## Consequences

The five-cycle read relies on the SRAM read data staying valid until after the capturing edge. Any change in the SRAM read timing or in the debug module's port arbitration needs the replay logic revisited.

## Source

src/sysctl/coremem.sv (coremem; bidx, cm_hold, dat_o)

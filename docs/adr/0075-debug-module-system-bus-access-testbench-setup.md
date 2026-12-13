# 0075. Debug module system bus access testbench setup

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

The test drives dbg_sba (in dbg_dm.sv) on the serial bus crossbar through the DMI request/acknowledge toggles. Master 0 is a core's sbus_master with random traffic to the same windows (round robin with the debugger; words 128-255 of window 1 and window 16 are the core's), master 1 is the debug module. Targets: register window 1 (256 words, byte selects honoured), memory window 16 (256 words), register window 3 (slow: 300 clks before its ack; records the crossbar's s_dbg flag), register window 5 (error response). Window 12 has no target. A DMI access is issued as the DTM makes it, in the TCK domain, a few clks apart. sberror values checked: 2 (no target, outside the regions, core-local region), 3 (misaligned), 4 (sbaccess 3), 7 (error response, and system bus in reset); no access happens while sberror is set; sberror is W1C. sbbusyerror is checked for sbaddress0 write, sbdata0 read and write while busy; sbaddress0 reads while busy are allowed. s_dbg must be set only for the debugger's frames. With the system bus in reset an access fails with sberror 7 and the registers stay; after reset accesses work again. dmactive 0 returns the registers to reset.

## Decision

The testbench uses these windows and error codes as the fixed expectations of the SBA behaviour.

## Consequences

Changes to the window map, the s_dbg flag or the sberror encoding must be mirrored in this testbench.

## Source

tb/dbg_sba_tb.sv, tb/tb_smem.sv (crossbar setup, dmi access task, reset case)

# 0088. The cJTAG and JTAG testbenches follow the bridge's edge timing and a 10 ns grid

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Debug_chip_tb drives chip_core (3 cores, blank flash, all pad inputs 1) through the cJTAG pads TCKC (pad 52) and TMSC (pad 53). The sequence is that of cocotb/jtag.py (CJtag, Debugger) and OpenOCD: reset escape, 3 TCKC cycles, selection escape, the OScan1 activation code, then OScan1 bits (Test-Logic-Reset, IR = DMI, dmcontrol = dmactive, dmcontrol = haltreq | dmactive, Run-Test/Idle until core 0 has halted). clk is 20 ns (50 MHz), TCKC and TCK 100 ns (10 MHz). The host changes TMSC at the falling edge of TCKC, as the bridge does, so TMSC edges fall while TCKC is high, 50 ns apart. Every edge is on a 10 ns grid (clk rises at 10 + 20k ns). debug_jtag_tb drives four-wire JTAG straight into the TAP (in the chip the cJTAG bridge drives these signals); TMS and TDI change on the falling edge of TCK, TCK rises 50 ns later, first TCK rise at 250 + 100k ns. Its debug module has one unconnected hart, which is enough for DTMCS and DMI register accesses. The io_cell in debug_chip_tb is a behavioural model with one flop in each direction, as the real cell (made of library cells), because the real one needs the PDK cells.

## Decision

Reproduce the real host timing so the figures match what OpenOCD produces, and keep every edge on the 10 ns grid gen_debug.py samples.

## Consequences

Gen_debug.py hard-codes cycle numbers and the 10 ns / 50 ns grids; a change to testbench timing or sequence needs the cycle numbers and cut ranges updated.

## Source

docs/wave/debug_chip_tb.sv, docs/wave/debug_jtag_tb.sv, docs/wave/debug.mk (io_cell model, TCKC/TMSC drive, TCK drive)

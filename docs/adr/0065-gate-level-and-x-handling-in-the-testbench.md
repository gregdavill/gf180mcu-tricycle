# 0065. Gate-level and X handling in the testbench

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

GL_INITREG sets the power-up value of flops that have no reset (SERV, the debug module's and the peripherals' datapaths, the io_cell DDR flops): random (default; a fixed seed), 0, 1, or x (no init). RTL simulation leaves them X and its if/case statements read an X as false; the netlist's gates do not, so an X that the RTL would have overwritten (a register loaded under a condition that does not depend on it) can stick (X-pessimism). Silicon powers up with 0s and 1s. The gate-level netlist is the signed-off powered netlist (final/, from make copy-final): flat, standard cells, pads, the SRAM and ROM macros (models take vdd/vss with USE_POWER_PINS) and the logo/ID cells; NUM_PROC_CORES (3 cores) and WDT_PRE_BITS do not apply, the watchdog prescaler is 2^16 as in silicon. RTL simulation sets WDT_PRE_BITS = 6 (watchdog tick every 64 clks, chip: 2^16). Core 0's bus is not in the gate-level netlist, so the PSRAM fetch test counts t0 instead of probing the bus (the loop is six 0x0012_8293 addi t0,t0,1 instructions plus a jump back), the GRAM data-access latency probe runs in RTL only, and tests that need a result word without a bus monitor poll it over JTAG (halt, read, resume). Gate-level builds have no -Wall (a warning for every tap and filler cell's unconnected well pins) and no waves unless WAVES=1 (the dump of the whole netlist is slow and large); they run the GL_TESTS subset unless COCOTB_TEST_FILTER says otherwise. In the GPIO B16-B19 test (pads 48-51: with B15 low copy B18/B19 inputs to B16/B17 outputs, B15 high the other way) pull-downs on B16-B19 and masks keep X from open pins out of OUT, because the io_cell DDR output path would keep an X.

## Decision

Gate-level runs use random flop init by default, the powered final netlist and a shortened watchdog only in RTL; tests that cannot observe core 0's bus at gate level use a different observable.

## Consequences

A test passing only with GL_INITREG=0 or 1 hides an X-pessimism bug; removing the pull-downs or masks makes the DDR output path propagate X; the watchdog tests assume tick 64 clks in RTL and 2^16 in gate level.

## Source

cocotb/chip_top_tb.py (GPIO B16-B19 test program; PSRAM latency, GRAM latency and fetch tests; make sim-gl setup; GL_INITREG; compile arguments)

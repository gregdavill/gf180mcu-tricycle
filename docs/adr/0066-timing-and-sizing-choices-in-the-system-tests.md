# 0066. Timing and sizing choices in the system tests

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

PSM IDLE is set to its maximum (about 40 us at 50 MHz) because SERV's accesses over the serial bus are a few hundred clks apart, longer than the default. rom_flash_init restores STREAM = 3 after firmware gave both FIFOs to the bus; the test calls it by setting DPC to its ROM entry (0x4000_07C8, fw/link/rom_syms.ld) and ra to a `j .` placed in GRAM at 0x4000_1000 + 0x7F0, an address unused by that test. GDB runs from a thread on wall-clock time while the simulator advances only while OpenOCD sends JTAG traffic. With three cores sharing the ROM fetches in the ROM-services test an instruction takes about 230 clocks, which sets the UART echo timeout.

## Decision

The tests use the maximum PSM IDLE, run rom_flash_init through the debugger, and size timeouts from the 230 clock figure.

## Consequences

A shorter IDLE makes the serial-bus accesses from core 0 end transactions early; fewer cycles per fetch or a different core count change the UART echo timeouts; GDB tests only progress while JTAG traffic flows.

## Source

cocotb/chip_top_tb.py (test_psm_psram_setup / PSM IDLE setup; flash helper rom_flash_init; GDB/OpenOCD test; ROM services from C test; UART echo test)

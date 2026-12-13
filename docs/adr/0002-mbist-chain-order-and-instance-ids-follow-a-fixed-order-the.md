# 0002. MBIST chain order and instance IDs follow a fixed order; the boot ROM under MBIST holds every core

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The JTAG TAP carries the IEEE 1500 wrapper serial port for the SRAM MBIST harnesses. mbist_ws has NUM_PROC_CORES + 5 links.

## Decision

The chain from TDI is: the cores' SRAMs (instance IDs 0 to N-1, N = NUM_PROC_CORES, daisy-chained core 0 to N-1), the boot ROM (ID N), PSM0's IMEM, TX FIFO and RX FIFO (IDs N+1 to N+3), PSM1's IMEM, TX FIFO and RX FIFO (IDs N+4 to N+6), then GRAM's four SRAMs (IDs N+7 to N+10). Instance IDs follow that order. While the boot ROM is under MBIST (rom_mbist) every core is held in reset, because the cores fetch from it.

## Consequences

Changing the number of cores, or reordering instances, changes the IDs that MBIST firmware and testers use and the wsi/wso wiring in chip_core.

## Source

src/chip_core.sv (jtag_tap u_jtag_tap, mbist_ws, rom_mbist, u_psm0, u_psm1, gram, rom_sbus, proc_wrapper)

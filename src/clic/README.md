# Interrupt controller

`clic.sv`: one per core, instantiated in `src/core/proc_wrapper.sv`, at
0xC000_0000 in every core (the core-local region: the bus master flags it
and the wrapper serves it with its own target, not the crossbar).

CLIC-inspired, not CLIC firmware compatible (CLINT-mode trap entry, own
source numbers and offsets; spec table `tab-clic-compat`), with one fixed level and priority and level-sensitive sources
only: per source an enable bit in the CLIC byte layout
(intip/intie/intattr/intctl), IE/IP bitmaps, and NEXT (highest pending
enabled source). Drives SERV's `i_timer_irq` (mcause 0x8000_0007), masked
in debug mode.

Bit-serial: `chip_core.sv` shifts a snapshot of the 31 sources to every
core on 2 wires (bit, start of rotation); the enables rotate in step and
two flops accumulate the line and NEXT per 32-clk rotation (latency up to
64 clks; handlers loop on NEXT until it reads 0xFFFF_FFFF).

| Source | |
|---|---|
| 0 | software interrupt (this core) |
| 1-4 | timer channels |
| 9, 10 | PSM0 `irq_o[0]`, `irq_o[1]` |
| 11, 12 | PSM1 `irq_o[0]`, `irq_o[1]` |
| 13-15 | MAILBOX doorbells, cores 0-2 |
| 16-19 | GPIO A interrupt lines 0-3 |
| 20-23 | GPIO B interrupt lines 0-3 |
| 26 | SPI |
| 27 | I2C |
| 28, 29 | DMA channels 0, 1 |

Sources 24, 25, 30 and 31 are reserved (0). The GPIO lines are the OR of
the pins that select them; edge modes latch in the GPIO (`src/gpio`), so
short pulses are not lost to the 32-clk snapshot.

Register map: `docs/common/regs/clic.adoc`. Test: cocotb `test_clic`.

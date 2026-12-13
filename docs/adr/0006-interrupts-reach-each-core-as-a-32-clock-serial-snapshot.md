# 0006. Interrupts reach each core as a 32-clock serial snapshot

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

32 interrupt sources go to every core's local controller. The CLIC is at 0xC000_0000 in each core; source 0 is each core's software interrupt.

## Decision

Source map: 1-4 timer channels, 5 UART RX, 6 UART TX, 7 TIMER0 TIMECMP, 8 watchdog early warning, 9-10 PSM0 irq_o[0]/[1], 11-12 PSM1 irq_o[0]/[1], 13-15 mailbox doorbells of cores 0-2, 16-19 GPIO A lines 0-3, 20-23 GPIO B lines 0-3 (pin interrupts, edge-latched or level in the GPIO), 24-25 reserved (0), 26 SPI, 27 I2C, 28-29 DMA channels 0-1, 30-31 reserved (0). Every 32 clks a snapshot is loaded into a shift register and shifted out one source per clk to every core: irq_ser carries source i while the rotation index is i, irq_sof marks index 0.

## Consequences

A core needs two wires instead of 31; source latency is up to two rotations (see the CLIC ADR). Mailbox doorbells use sources 13 + n, only cores 0-2 have one (a $warning is issued for more than 3 cores).

## Source

src/chip_core.sv (irq_cnt, irq_sreg, irq_ser, irq_sof); src/clic/clic.sv

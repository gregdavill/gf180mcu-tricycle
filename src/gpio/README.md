# GPIO

`gpio.sv`: GPIO A (32 pins, 0x4000_3000) and GPIO B (pads 32-47,
0x4000_4000).

Bit-serial: each pin is a `gpio_cell` with its register bits (out, dir,
pull-up, pull-down, slew, Schmitt, ALT) and one scan flop; the scan flops
form a chain through the pins, like a boundary scan chain. The embedded
bus port (`sbus_port`) has no data register, so the frame's data beats
shift the chain directly:
a write applies the shifted data in every pin at once with one update
strobe (the pads never see partial values), a read captures each pin's
selected register and the chain shifts out as the response. No wide data
buses, and no extra cycles over a plain register access.

OUT and DIR have SET/CLR/TOG aliases, ALT has SET/CLR (atomic between
cores). The pad configuration (PU, PD, SLEW, SCHMIT) is write-only, so
each pin's capture mux only covers OUT, DIR, IN, ALT and IRQ_PEND; it has
no aliases (one owner sets it up). Register map:
`docs/common/regs/gpio.adoc`.

Interrupts: each port has four lines (`irq_o`, CLIC sources 16-19 for
GPIO A, 20-23 for GPIO B). Each pin has a mode (off, level, edge, both
edges), INV (low / falling) and a line select, and a PEND flop clocked
every cycle behind the io_cell input flop: edges latch until a write of 1
to IRQ_PEND (0xA0), so a one-clock pulse is enough; levels follow the
pin. The configuration is written through 32 aliases IRQ_CFG
(0x100 + 4 * {line, inv, mode}) with a pin mask as data, so no SET/CLR
or read-modify-write is needed; it is write-only. Firmware definitions:
`fw/lib/gpio.h`. The alternate functions are wired in `chip_core.sv`.
Test: `make test-gpio`.

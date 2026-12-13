# Timer

`timer.sv`, registers at 0x4000_9000 (`WITH_TIMER` in `chip_core.sv`).

Bit-serial: 4 channels, each with 16-bit CNT/TOP/CMP shift registers that
rotate one bit a clk; one 16-clk rotation is one tick (prescaler 1-256).
Down count with reload (period TOP + 1), PWM output CNT < CMP plus its
complement, one-shot, input capture (CNT -> CMP), gating. Register
accesses swap a ring through a 16-bit buffer in one
rotation, so nothing depends on access timing.

Pins (GPIO A, ALT): outputs 0-7 on A10-A17 (channels, then
complements), inputs 0-7 on A18-A25. Interrupt levels:
the channel's wrap or capture flag. Register map: `docs/common/regs/timer.adoc`.

Timebase (page 8): TIME, a free-running 32-bit counter (+1 a clk; a read
returns the value at its strobe), and TIMECMP: TIME == TIMECMP sets
STATUS bit 8 and irq_time (CLIC source 7), held until TIMECMP is written
or the flag cleared. CTRL_SET/CTRL_CLR start or stop only the channels
written as 1 (no race with other cores or a one-shot's own stop).
Tests: `make test-timer`, cocotb `test_timer`.

# 0078. I2C testbench bus and slave models

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

The bus is open drain with pull-ups (slow rise, 150 ns; fast fall); the master sees it through the I/O cell flops (OE flop at the pad). The slave is an EEPROM-like model at address 0x50 (256 bytes, an address pointer set by the first written byte, auto-increment) that stretches SCL after every ACK bit. A protocol checker requires that SDA does not change while SCL is high except for START/STOP (as seen by the slave). Expected timing: at the reset DIV, 100 kHz SCL; at 400 kHz DIV is 0x1E and the period is 4 * 31 clks plus rise and sync; at DIV 9 a quarter is 10 clks (200 ns). High time is two quarters counted from SCL seen high (rise plus sync is extra); low time is at least two quarters. A START waits for the other master's STOP and then four free quarters (t_BUF; DIV 9: 200 ns... four quarters); a repeated START does not wait. A bus left without STOP (SDA rises while SCL is low, lines released) is freed by a waiting START after TOUT 1 = 64 quarters (12.8 us) of both lines high, with no TO. Clock-stretch timeout: a slave holding SCL low after the address byte (START, 8 bits, before the ACK bit) gives TO, DONE and both lines released with TOUT 1. The slave still pulls SDA low for its ACK (cut off by the stretch timeout); it times out too, as an SMBus device would, and lets go. TOUT 0 disables the timeout: a 40 us stretch at 200 ns quarters, longer than TOUT 1 allows, completes.

## Decision

The testbench encodes these timings as the expected behaviour of the master.

## Consequences

DIV, TOUT or synchroniser latency changes require new expected values here.

## Source

tb/i2c_tb.sv (pin model, EEPROM model, protocol checker, timing checks)

# 0031. SPI transmit shift register has a reset

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Most data flops in the SPI block have no reset. MOSI is sr[7] and goes to the I/O cell's DDR output path, which holds an X in RTL simulation if its input is X.

## Decision

Sr is reset to 0, so MOSI is defined from reset on, even though no transfer has started.

## Consequences

Removing the reset (to save area) shows an X on MOSI in simulation until the first byte is loaded, and can fail testbenches that check pin levels. The load of DATA into sr is allowed only while BUSY is clear (bit 0 uses !busy, later bits use dat_ok).

## Source

src/spi/spi.sv (sr)

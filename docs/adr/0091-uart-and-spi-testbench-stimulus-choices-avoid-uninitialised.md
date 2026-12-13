# 0091. UART and SPI testbench stimulus choices avoid uninitialised receive state

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

UART: DIV values are small so a whole frame fits one figure. TX uses DIV = 0x0028 (2.5 clks a bit: the fraction stretches every second bit), one byte 0x35. RX uses DIV = 0x0020 (2 clks a bit, the least), byte 0xA6 on rxd (the block input, after the I/O cell flop), then a read of DATA. A first frame (0x00) is sent and not shown because rx_sr has no reset. SPI: the master sends 0xA5, the slave 0x3C, with AUTOCS; a first transfer is not in a figure because the receive register has no reset; then mode 0 at DIV = 1 (SCK = clk / 4) and modes 0-3 at DIV = 0 (SCK = clk / 2).

## Decision

Run a throw-away first transfer so the figured transfers do not show x in the receive registers.

## Consequences

Removing the first frame or transfer makes the figures start with x data. The sampler indices in gen_spi.py (0 = preload, 1 = mode 0 DIV 1, 2-5 = modes 0-3 DIV 0) depend on the order.

## Source

docs/wave/uart_tb.sv, docs/wave/spi_tb.sv, docs/wave/gen_uart.py, gen_spi.py

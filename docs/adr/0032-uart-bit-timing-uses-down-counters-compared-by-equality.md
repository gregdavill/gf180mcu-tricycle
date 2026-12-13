# 0032. UART bit timing uses down counters compared by equality

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The baud rate is DIV in 1/16 clk (12.4 fixed point, DIV >= 0x0020).

## Decision

Each direction has a 12-bit counter loaded with DIV[15:4] that counts down to 1 and fires on equality with 1, so no magnitude comparator is needed. At each bit boundary DIV[3:0] is added into a 4-bit accumulator; its carry makes that bit one clk longer (tx_xtra / rx_xtra), so the average bit is DIV / 16 clks. The RX start bit loads DIV[15:5] (half a bit); the start bit must still be low there, then each bit is sampled one bit period later, mid bit. A byte whose stop bit is low is dropped.

## Consequences

DIV must be at least 0x0020 (source comment; no reason given, presumably the equality test needs a count above 1). The counters are 12 bits wide.

## Source

src/uart/uart.sv (tx_cnt, rx_cnt, tx_acc, rx_acc, tx_xtra, rx_xtra)

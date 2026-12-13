# 0001. Two reset domains: rst_n_por for the debug module and watchdog cause, rst_n_sync for everything else

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The pad reset must assert asynchronously and release synchronously to clk. The debugger (ndmreset) and the watchdog (SYSCTL, wdt_rst) must be able to reset the chip without losing their own state.

## Decision

A two-flop synchroniser gives rst_n_por (async assert, sync release). rst_n_por resets the debug module and the watchdog's reset cause and pulse in SYSCTL. A second flop on rst_n_por produces rst_n_sync, which goes low when dbg_ndmreset or wdt_rst is set; all other logic uses rst_n_sync.

## Consequences

A module on rst_n_sync is reset by ndmreset and by the watchdog; the debug module and the watchdog cause logic must stay on rst_n_por or they would clear themselves.

## Source

src/chip_core.sv (rst_n_sync_r, rst_n_por, rst_n_sync, dbg_ndmreset, wdt_rst)

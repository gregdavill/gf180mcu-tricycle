# 0092. SYSCTL testbench copies chip reset logic and shortens the watchdog tick

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The watchdog tick is 2^2 clocks (PRE_BITS = 2) here; the chip uses 2^16 (src/chip_core.sv WDT_PRE_BITS). The reset loop is copied from the chip so it is real: from chip_core.sv the reset synchroniser (rst_n_por) and the rst_n_sync flop that the watchdog request (wdt_rst) pulls low; from proc_wrapper.sv each core's reset flop (core_rst = HELD), which waits for the core's bus master to be idle (m_idle, wb_stb: stimulus in the testbench) before it holds the core, and the byte port of its SRAM (a byte-wide memory with a registered read, enabled by cm_sel). The COREMEM test word is core 1, local 0x010.

## Decision

Copy the logic and shorten only the tick so the expiry fits one figure.

## Consequences

A change to the reset synchroniser, the core reset flop or the SRAM byte port needs the same change here. The slot numbers in gen_sysctl.py depend on PRE_BITS = 2.

## Source

docs/wave/sysctl_tb.sv (PRE_BITS, rst_n_por, rst_n_sync, core_rst, cm_sel), docs/wave/gen_sysctl.py

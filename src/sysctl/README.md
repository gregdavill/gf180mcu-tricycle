# System control

| File | Registers | |
|---|---|---|
| `sysctl.sv` | 0x4000_F000 | core run control (RUN, RUN_SET/RUN_CLR, HELD; every core starts released into the boot ROM), core count, watchdog, reset cause |
| `coremem.sv` | 0x4000_2000 | byte window into a held core's SRAM (the boot loader fills the cores through it) |

Watchdog (`sysctl.sv`, register map in `docs/common/regs/watchdog.adoc`): a 16-bit
down-counter ticking every 2^16 clks (1.3 ms at 50 MHz, up to 86 s),
paused while any hart is halted in debug. WDT_CTRL (EN, LOCK, IRQ_EN)
takes writes only with the key 0x5A in [31:24]; LOCK blocks CTRL and
LOAD until reset. A kick (0xA5C3 to WDT_KICK) reloads; any other kick
value while enabled resets at once. Early warning (CLIC source 8) while
the count is below LOAD / 2. At 0 the watchdog requests a 16-clk reset of
everything on `rst_n_sync` (as the debugger's ndmreset does). RSTCAUSE
(WDT, DBG; write 1 to clear) and the reset pulse are on the pad reset
only, so software can tell a watchdog or debugger reset from power-on.
Test: cocotb `test_watchdog` (2^6-clk tick in simulation, `WDT_PRE_BITS`).

Boot (`fw/boot/boot.S`): every core starts in the ROM. Core 0 holds the
others (RUN), waits for HELD, sets up PSM1 and the flash bridge, loads the
images through COREMEM, writes each core's entry into its mailbox MSG and
rings the doorbells of the run mask, then releases everyone; the other
cores park in the ROM polling their doorbell (PEND) and jump to MSG when
it rings. Blank or missing flash, or a trap: every core parks.

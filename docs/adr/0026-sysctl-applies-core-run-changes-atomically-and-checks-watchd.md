# 0026. SYSCTL applies core run changes atomically and checks watchdog writes bit by bit

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

RUN, RUN_SET and RUN_CLR are written through a serial frame. Cores must never see an intermediate value, and one that would leave every core held must not lock the chip up. The watchdog writes are protected by keys (CTRL needs [31:24] = 0x5A, KICK needs 0xA5C3 in [15:0]). The watchdog counter is 16 bits and ticks every 2^PRE_BITS clks (2^16), paused while any hart is halted in debug; writes to it take a full word and ignore byte selects.

## Decision

The RUN data bits collect in run_wr as the frame arrives and apply together at the end of the access; a result of 0 releases core 0 (bit 0 forced to 1). RUN_SET and RUN_CLR change only the cores written as 1, so cores can start and stop others without a read-modify-write race. Watchdog write data is checked bit by bit as it arrives: CTRL's low bits wait in wr_lo for the key, key_ok/kick_ok track the constants; LOAD bits go straight into their register. Early warning (irq_wdt, CLIC source 8) is a level while EN, IRQ_EN and counter < LOAD/2; a kick clears it. At counter 0 (or a bad kick) wdt_rst requests a 16-clk reset of everything on rst_n_sync, including the other SYSCTL registers. RSTCAUSE and the reset pulse counter are on rst_n_por, so the pulse runs to its end and the watchdog comes back off; RSTCAUSE is 0 after a pad reset. HELD (RO) shows RUN = 0 taking effect only once the core's bus access has ended (or MBIST, or a debug hart reset). BOOTED is set by writing 1 and cleared only by rst_n_sync reset sources (pad, watchdog, ndmreset); a core that enters the ROM with BOOTED = 1 goes straight to its MSG entry.

## Consequences

The reset pulse must stay on rst_n_por or the watchdog reset would cut itself short. The core 0 forced release is what prevents a lock-up.

## Source

src/sysctl/sysctl.sv (sysctl; run_wr, wr_lo, key_ok, kick_ok, wdt_rst, rst_n_por)

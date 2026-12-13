# 0112. The MBIST engines run on the memory's own clock; TCK reaches them only through synchronisers and a clock mux at the clock root

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Two clock domains per harness: TCK (WRCK) holds the 1500 wrapper registers (mbist_1500); clk (SRAM port 1 clock / ROM clock) holds the march or signature engine. Tests should run at speed. A slow test must also be possible.

## Decision

The engine runs on the memory's clock, so MBIST is at speed when clk is the functional clock. For a slow test, TCK is selected onto clk at the clock root with one mbist_clkmux per clock domain, shared by every memory in it; the harness itself has no TCK clock path. Crossings TCK -> clk: EN through a 2-flop synchroniser; START as a toggle with acknowledge; the other MB_CTRL fields are quasi-static (written together with START, sampled only after the toggle has been synchronised); WRSTN synchronised into clk as the engine reset. Crossing clk -> TCK: status is captured directly into the 1500 shift register without a synchroniser. The capture flop and the next shift stage act as the synchroniser, and the multi-bit fields are static once READY is seen. The START acknowledge returns through a 2-flop synchroniser. In the SRAM harness START is accepted only when EN is synchronised and the port clocks are ready (en_s & clk_ready); with EN low a pending START is dropped (discard). In the ROM harness the signature and MB_EXP are both static once DONE is set, so the fail compare (sig != exp_sig) is safe across domains. The ready flag is (done | halted) & ~pending, so a host polls only a stable result.

## Consequences

Changing MB_CTRL fields other than EN/START while the engine is busy, or reading status before READY, can give an inconsistent multi-bit value. In this chip tck_sel is not connected, so MBIST always runs at speed (README).

## Source

Src/mbist/mbist_r1w.sv, src/mbist/mbist_rom.sv, src/mbist/mbist_1500.sv (mbist_r1w, mbist_rom, mbist_1500 status capture)

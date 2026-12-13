# MBIST

Origin: gf180-sram-mbist, commit 365a3f4 (rtl/), copied 2026-10-12;
maintained in this repository since 2026-12-13.
The 1R1W SRAM harness with its SRAM block (sram_r1w) and the ROM harness
with its ROM block (rom_block). The JTAG TAP (jtag_tap.sv) came with it and lives in src/jtag/.

Notes for this chip:
- GF180_CELLS is not defined: the clock gates (latch + AND) synthesise
  from the behavioural models.
- P2_CLK_MUX = 0: both SRAM ports run on the core clock.
- tck_sel (TCK at the clock root) is not connected; MBIST runs at speed.
- Local change: `sram_r1w` and `mbist_r1w_wrap` take `COLMUX` (default 4);
  128 x 32 with `COLMUX = 2` picks `R1W8T_Block_128x32_m2` (2:1 column
  mux), `COLMUX = 1` `R1W8T_Block_128x32_m1` (no column mux). Not upstream.
- Local change: `rom_block` has a ROM_2048x8 branch (2048 x 8).
- Local change: in `mbist_r1w`, `q2_r` loads on `bist2` with a load enable
  (`always_ff ... if (bist2) q2_r <= s_q2`) instead of upstream 77ebf42's
  clock gate: the 3.3 V library has no ICG cell (TRM MBIST section).

Document references in the sources: `docs/mbist.adoc` (in
`mbist_1500.sv`) is the source repo's. In this repo the MBIST chapter of
the TRM, `docs/trm/sections/mbist.adoc`, carries the chip's part of it:
the chain and WIR codes ("Chain", "WIR codes"), the wrapper registers and
algorithms, and the procedure.

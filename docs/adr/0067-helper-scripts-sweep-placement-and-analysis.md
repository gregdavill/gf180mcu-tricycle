# 0067. Helper scripts: sweep, placement and analysis

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Fmax_sweep.tcl is run through scripts/fmax_sweep.py, which sets the FMAX_* variables from one corner of the run's OpenROAD.STAPostPNR step; it loads the post-PnR netlist and SPEF for that corner and bisects CLOCK_PERIOD, re-applying the signoff SDC at each step so I/O delays scale with the period; it is STA only, with no re-optimisation at the new period. The SRAM macros' worst path is reported separately because port 2 is a half-cycle path. gen_iob_placement.py places cells in lines per pad, the first line nearest the pad; the output XOR and flops come first because they set clock-to-pad; synthesis-named glue (D-input XORs, ties) is left to the placer. gen_rom.py's MISR constants must match the mbist_rom.sv defaults. area.py: instance names may contain dots inside a generate scope. macro_placer.py encodes congestion as one byte per bin: 0..250 is ratio * 200 (1.25 = 250), 255 means no tracks. macro_placer_png.py draws on an RGB image because RGBA drawing blends. macro_placer_analysis.py keeps the geometry shared with scripts/macro_placer.html in step with it; its hard placement rules are: the core grid's Metal4 straps stop at the PDN halo, and where one overlaps a Metal5 strap by less than a via there is no via (PDN-0110); a column of rows between two macros side by side, or between a macro and the core's left/right edge, needs a whole core Metal4 strap in it or no rows at all; a rotated macro's Metal3 stripes take the Metal5 straps directly, and a strap that only grazes a stripe's end leaves no room for the via. mkflash.py: SRAM_BYTES = 0x170 is the 512 B SRAM minus 36 registers (WITH_CSR). gen_padframe_doc.py: COB schematic signal nets are bidir_n, clk, rst_n, an_n, in_n (an_/in_ are bidir 46, 47, 52, 53 and 48-51); finger number equals pad number.

## Decision

These rules are encoded in the scripts and checked by make macro-placer (--check).

## Consequences

The HTML page and Python geometry must change together; the MISR constants must follow mbist_rom.sv; the sweep reports setup at fixed optimisation, so it is a lower bound on the achievable period only for the routed netlist.

## Source

scripts/fmax_sweep.tcl; scripts/gen_iob_placement.py; scripts/gen_rom.py; scripts/area.py; scripts/macro_placer.py; scripts/macro_placer_png.py; scripts/macro_placer_analysis.py; scripts/mkflash.py; scripts/gen_padframe_doc.py

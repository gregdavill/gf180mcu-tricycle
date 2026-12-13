# R1W8T_Block_128x32_m2

c4m-flexmem 1R1W 8T SRAM, 128 words x 32 bits with a 2:1 column mux: 64
rows x 64 columns, 494.44 x 190.905 um (0.0944 mm^2, 9 % less than the
4:1 `R1W8T_Block_128x32`'s 908.92 x 114.045 um; aspect 2.6 against 8.0).
gf180-flexmem-dp `out_r1w/` (`gen_r1w.py --colmux 2`, c4m-flexmem
3d665d1). Same ports and behaviour as the 4:1 macro (`verilog/` is its
model renamed); the q2 pins are at a 12.56 um pitch, 10 um inside the top
edge (power straps: `librelane/pdn/pdn_r1w_128x32_m2.tcl`).

Used by the PSMs with `PSM_SRAM_COLMUX = 2` in `src/chip_core.sv` (the
macros config lists this cell instead of `R1W8T_Block_128x32`).

`lib/` and `doc/` are the generator's characterisation
(`out/sram_r1w8t_128x32_m2`, c4m-flexmem fc6471a, ngspice on the reduced
critical-path netlist): q2 4.43 ns after the rising clk2 edge at SS (the
4:1 macro 4.16 ns), q1 3.68 ns. The late model per corner; the `_early`
files are for hold analysis. (An estimate scaled from the 4:1 macro, q2
4.60 ns, stood in before.)

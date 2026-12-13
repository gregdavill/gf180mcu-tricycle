# R1W8T_Block_128x32_m1

c4m-flexmem 1R1W 8T SRAM, 128 words x 32 bits without a column mux: 128
rows x 32 columns, 293.48 x 324.67 um (0.0953 mm^2, aspect 0.9 against
the 2:1 `R1W8T_Block_128x32_m2`'s 2.6). gf180-flexmem-dp `out_r1w/`
(`gen_r1w.py --colmux 1`, c4m-flexmem f0d0ed8). Same ports and behaviour
as the other 128x32 macros; the q2 pins are in 16 pairs at a 12.56 um
pitch, 10 um inside the top edge (power straps:
`librelane/pdn/pdn_r1w_128x32_m1.tcl`).

Used by the PSMs' TX/RX FIFOs with `PSM_FIFO_COLMUX = 1` in
`src/chip_core.sv`.

`lib/` and `doc/` are the generator's characterisation
(`out/sram_r1w8t_128x32_m1`, ngspice on the reduced critical-path
netlist): q2 5.17 ns after the rising clk2 edge at SS (the _m2 macro
4.48 ns), 3.25 ns at TT. The late model per corner; the `_early` files
are for hold analysis.

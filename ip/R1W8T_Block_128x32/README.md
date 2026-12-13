# R1W8T_Block_128x32

c4m-flexmem 1R1W 8T SRAM, 128 words x 32 bits, 908.92 x 114.05 µm
(gf180-flexmem-dp `out_r1w/`, c4m-flexmem ad19ef333d, DRC and LVS clean).
The PSM's IMEM and TX/RX FIFOs (`ip/psm`).

Port 2 is self-timed: q2 changes after the rising clk2 edge of the read
and holds until the next read (the 512x8 drives q2 on the falling edge).

`lib/` and `doc/` are the generator's characterisation
(`out/sram_r1w8t_128x32`, ngspice on the schematic netlist): q2 4.16 ns
after the rising clk2 edge at SS. The late model per corner; the
`_early` files are for hold analysis (OpenSTA `read_liberty -min`).

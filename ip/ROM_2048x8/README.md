# ROM_2048x8

c4m-flexmem via1 NOR mask ROM, 2048 x 8 bits (128 rows x 128 columns,
16:1 column mux), 287.56 x 251.36 um; gf180-flexmem-dp `out_rom/ROM_2048x8`
(c4m-flexmem fc6471a; DRC and LVS clean; package `out/rom_2048x8`). The boot ROM (`src/core`,
`make boot-rom`): `gds/ROM_2048x8_base.gds` and `spice/ROM_2048x8_base.spi`
are the unprogrammed layout and netlist, `tools/rom_patch.py` with
`tools/ROM_2048x8_patch.json` adds the image's programming vias and writes
`gds/ROM_2048x8.gds` and `spice/ROM_2048x8.spi`. `verilog/` is the model
(image from `+ROM_2048x8_hex=`), `vh/` the blackbox.

A read: ce = 1 at a rising clk edge samples a; q changes after that edge
(self-timed capture in the clk high phase) and holds until the next read,
as for the ROM_512x8.

`lib/` and `doc/` are the generator's package (gf180-flexmem-dp
`out/rom_2048x8`, 0c5db70): late and early Liberty per corner, characterised
on worst-case images, so they hold for any contents. At SS 125 C: minimum
period 9.8 ns, clock high 5.5 ns, low 4.3 ns, clk -> q 5.83 ns (TT 6.3 /
3.55 / 2.75 / 3.74 ns).

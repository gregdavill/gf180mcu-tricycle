# Core wrapper and boot ROM

`proc_wrapper.sv`: one per core. SERV (`src/servile`), its SRAM with the
MBIST harness, the serial bus master (`src/sbus`), the core-local region
(0xC000_0000: the interrupt controller, `src/clic`) and the run/reset and
debug hooks. Every core resets to 0x4000_0000, the boot ROM. The SRAM is
the `R1W8T_Block_512x8` macro (`ip/R1W8T_Block_512x8`).

`rom_sbus.sv`: the boot ROM, a serial bus target in `chip_core`
(register window 0, 0x4000_0000; the 2 KB image aliases within the 4 KB
window), shared by all cores. The `ROM_2048x8` via1 mask ROM macro
(`ip/ROM_2048x8`) sits behind its MBIST harness (`boot_rom.sv`) on the
IEEE 1500 chain after the cores' SRAMs (instance ID = number of cores);
while it is under MBIST every core is held in reset. A word read is four
byte reads (the ack comes five clks after the frame); writes are
acknowledged without effect. `make boot-rom` builds `fw/boot` and writes
the image (`boot_rom.hex`), `boot_rom.sv` (with the image's expected
MBIST signature) and the via-patched macro GDS and netlist in
`ip/ROM_2048x8`. Both macros gate their clocks internally from their
enables.

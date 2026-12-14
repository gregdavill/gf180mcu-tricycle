# tricycle

A gf180mcu (3.3 V) microcontroller for a wafer.space MPW slot (1x0p5):
three bit-serial SERV RISC-V cores (RV32I) on a serial peripheral bus,
built with LibreLane from the wafer.space project template.

- Cores: three SERV cores, each with a local SRAM (code and register
  file), a CLIC and a serial bus master. Core 0 boots from SPI flash
  through the boot ROM.
- Memory: 2 KB shared GRAM, 2 KB boot ROM, SPI flash (execute in place)
  and quad-SPI PSRAM through two programmable state machines (PSMs) with
  memory bridges.
- Peripherals: GPIO A (32 pins) and GPIO B (20 pins), TIMER0 (4 PWM /
  capture channels and a timebase), UART, SPI master, I2C master, a
  2-channel DMA, a mailbox with doorbells, SYSCTL and a watchdog.
- Debug: RISC-V debug module (halt, step, program buffer) over cJTAG
  (two pads); MBIST for every SRAM and the ROM over JTAG.
- Process: gf180mcuD, `gf180mcu_as_sc_mcu7t3v3` standard cells,
  `gf180mcu_ocd_io` pads, R1W8T SRAM macros. Target clock 50 MHz.

## Documents

- Design specification and technical reference manual (TRM):
  `make docs` renders `docs/build/tricycle-spec.pdf` and
  `docs/build/tricycle-trm.pdf` from `docs/spec` and `docs/trm`.
- READMEs in the source directories (`src/*/README.md`).

## Layout

| Directory | Contents |
|-----------|----------|
| `src/` | RTL: `chip_top.sv` (pads), `chip_core.sv` (everything else), one directory per block |
| `ip/` | Macros and IP: SRAM and ROM macros, MBIST, PSM, cJTAG, SERV, logos |
| `fw/` | Boot ROM, PSM programs, linker scripts and runtime |
| `cocotb/` | Chip-level testbench (`chip_top_tb.py`) and JTAG/debug helpers |
| `cocotb/blocks/` | Block-level cocotb tests, one directory per block (ADR 0131) |
| `cocotb/lib/` | Shared test code: SBUS driver/monitor/target, RDL register model helpers, coverage |
| `tb/` | PSM program tests against the PSM reference model (Python) |
| `librelane/` | Flow configuration: slot, macros, SDC, pad placement |
| `scripts/` | Macro placer, flash image builder, pad placement generator |
| `docs/` | Specification and TRM (AsciiDoc) |
| `rdl/` | SystemRDL register maps: one file per block, `tricycle.rdl` places them in the core address map |

## Use

Run everything in the Nix shell (`nix develop`).

```
make sim          # chip-level RTL simulation (cocotb, Icarus Verilog)
make test-blocks  # block-level cocotb tests, ends with the coverage report
make test-blocks BLOCKS="uart spi"   # a subset
make coverage     # print the merged coverage of the last block-level run
make test         # block tests and the PSM program tests
make docs         # specification and TRM
make rdl-check    # compile the SystemRDL maps, check them against the docs
make macro-check  # macro placement rules, before a harden
make librelane    # full flow (synthesis to GDS); results in final/
```

`make sim` takes `COCOTB_TEST_FILTER` (a regular expression of test
names) and `SIM_BUILD` (the build directory). The PDK comes from
`make clone-pdk` (Ciel).

## Releases

Tags are `vMAJOR.MINOR.PATCH` (ADR 0132). MAJOR is the silicon revision:
the RTL and GDS of v1.x.y are those of v1.0.0. MINOR adds firmware,
examples or documents; PATCH fixes errata and documents. Candidates are
`vX.0.0-rc.N`.

```
make release VERSION=v1.0.0-rc.1   # dist/v1.0.0-rc.1/: final/ tar.gz, GDS .gz + .sha256, spec and TRM PDFs, SHA256SUMS
```

## License

Apache-2.0. See `LICENSE`.

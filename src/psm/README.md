# PSMs and memory bridges

Two PSMs (`psm.sv`, programmable state machine I/O), each with a memory
bridge (`psm_mem_bridge.sv`), instantiated through `psm_mem.sv`. A bridge
serves a serial bus memory window with a program on its PSM through the
PSM's stream ports: the program does the device protocol, the bridge the
parts a program cannot do cheaply (sequential detection, byte lanes,
commands that hold CS, never hanging the bus). They replace the QSPI
controllers. Register map and request format:
`docs/common/regs/psm-bridge.adoc`.

| | PSM0 | PSM1 |
|---|---|---|
| pins | 16, top pads 30-45 (GPIO A 30-31, B 0-13) | 8, bottom pads 2-9 (GPIO A 2-9) |
| PSM registers | 0x4000_5000 | 0x4000_7000 |
| bridge registers | 0x4000_6000 | 0x4000_8000 |
| memory window | 0x8100_0000 | 0x8000_0000 |
| program | `fw/psm/psram.s`: quad SPI PSRAM (APS6404-class) on pins 0-5 | `fw/psm/flash.s`: SPI flash, READ 0x03, on pins 0-5 |
| interrupts (CLIC) | 9, 10 | 11, 12 |
| MBIST instance IDs | cores + 1 to + 3 | cores + 4 to + 6 |

Each PSM's pins are adjacent pads on one edge, with its three 128x32
macros on that edge: a PSM drives the I/O cells' D inputs straight from
its decision (SPEC 5.4), so its pins must stay close. CS, SCK and IO0-IO3
of each SPI device (pads 2-7, 30-35) are constrained in
`librelane/chip_top.sdc` against a generated clock on SCK.

| | |
|---|---|
| `psm_mem.sv` | one PSM (`psm_sbus`, `WITH_MEMWIN = 0`) with its bridge; the PSM held in reset while its macros are in MBIST mode (its register window then answers with errors) |
| `psm_mem_bridge.sv` | the bridge |
| `fw/psm/flash.s`, `fw/psm/psram.s` | the programs |
| `tb/psm_flash_test.py`, `tb/psm_psram_test.py` | each program on the PSM reference model against a device model (`make test-psm-flash`, `make test-psm-psram`) |
| cocotb `test_boot`, `test_flash_mem`, `test_psm_psram`, `test_psm` | the chip |

## Boot

The boot ROM (`fw/boot/boot.S`) loads `fw/psm/flash.s` into PSM1's IMEM
from the ROM (`scripts/psm_header.py` at `make boot-rom`), configures PSM1
and its bridge from a table, then reads the boot image with word loads
from 0x8000_0000 (sequential runs: the flash streams on with CS low).
The flash pins (pads 2-7) are in ALT mode from reset. Boot takes about
42,000 clks for two 100-byte images.

## Bring-up of a program

1. Load the program into the PSM's IMEM (base + 0x400), assembled with
   `src/psm/tools` (`python3 -m psm.asm`). `psram.s`: set `IDLE` for the
   clock and the device's CS low limit.
2. PSM registers: EXECCTRL START = the `start` label, WRAP 0-127;
   SHIFTCTRL OUT_LEFT, IN_LEFT, WIDE 8, IN_DLY (calibrated); PINCTRL
   OUT/SET_BASE 2, SET_COUNT 4, IN_BASE 2 (PSRAM) or 3 (flash: SO);
   SIDECTRL lane 0 = pin 1 (SCK, idle 0), lane 1 = pin 0 (CS, idle 1);
   PIN_SYNC_BYPASS pins 2-5; STREAM TX_SRC, RX_SNK (its reset value: the
   bridge owns both FIFOs); CTRL EN.
3. GPIO ALT bits for the pins.
4. Bridge: TIMEOUT, CS_MAX, then CTRL EN, SEQ_EN, PAGE (1 KB for
   APS6404).

Commands (`CMD_DATA`, `CMD`, `RSP`): up to 32 bits out on IO0, then input
(flash: up to 32 bits on SO; PSRAM: up to 16 clocks of IO0/IO1). HOLD keeps
CS low for a CONT command, e.g. a flash page program: WREN, then 0x02 and
the address with HOLD, then the data with CONT (and HOLD while more
follows).

Faults end in an error response, so the core takes an access fault
(mcause 5 load, 7 store, 1 fetch) instead of hanging or reading
0xFFFF_FFFF: a bridge access while the bridge is disabled or abandoned
after its TIMEOUT, a CMD write in either case, and a PSM register or PSM
memory window access the PSM has not acked within 4095 clks (TXF full,
RXF empty, ...; `psm_sbus` `WAIT_MAX`), which takes no effect and sets
PSM STATUS bit 12 (write 1 to clear). While the PSM is held for MBIST,
its register window answers every access at once with an error (no
STATUS bit). Bridge TIMEOUT = 0 is the longest timeout (65536 clks), not
"no timeout", so no access can wait forever.

After a bridge timeout (STATUS.TIMEOUT, CTRL.EN cleared) reset the PSM
(CTRL.EN 0, TX/RX flush, RESTART), clear STATUS.TIMEOUT and enable the
bridge again; no chip reset is needed (cocotb `test_psm_fault`).

## PSM core: origin and local changes

Origin: programmable-state-machine-io, commit 4dd027f (rtl/, tools/psm),
copied 2026-10-13; maintained in this repository since 2026-12-13
(`psm*.sv` here other than `psm_mem*.sv`, and `tools/psm`). Programmable state machine I/O: specification
(docs/SPEC.md), implementation notes (docs/rtl.md), reference model and
assembler (tools/psm) in the source repo. `rtl/sbus_port.sv` is not
copied: it is this chip's `src/sbus/sbus_port.sv` (identical).

Local changes (MBIST hookup, SPEC 13.4 "Memories"):
- `psm_ram`: parameters `MBIST`, `INST_ID` and the IEEE 1500 port
  (`wrck` ... `wsi`, `wso`, `mbist_mode`). With `MACRO` and `MBIST` the
  macro sits in `mbist_r1w_wrap` (ip/mbist, `P2_CLK_MUX` = 0); otherwise
  `wso = wsi`.
- `psm_fifo`, `psm`, `psm_sbus`: pass `MBIST`, `INST_ID` and the port
  through. `psm` chains IMEM (`INST_ID`) -> TX FIFO (+1) -> RX FIFO (+2)
  and ORs the three `mbist_mode` outputs.
- `psm_ram`, `psm_fifo`, `psm`, `psm_sbus`: `COLMUX` (default 4) picks the
  128-word macro variant (2: `R1W8T_Block_128x32_m2`, 1:
  `R1W8T_Block_128x32_m1`) and sets the MBIST harness's `ROW_LSB` to
  log2(COLMUX). `psm` and `psm_sbus`: `FIFO_COLMUX` (default `COLMUX`) is
  the TX/RX FIFOs' variant.
- `psm_sbus`: with `WITH_MEMWIN = 0` the memory window's `sbus_port` and
  buffer are left out as well; `psm_regs` marks its unused memory window
  inputs for lint.
- `sbus_port` has an `err` input (error response, this chip's
  `src/sbus`). `psm_sbus`: bounded wait (`WAIT_MAX`, 4095 clks): an
  access the PSM has not acked by then gets an error response without
  taking effect and sets STATUS bit 12 (TIMEOUT, write 1 to clear).
- `psm_regs`, `psm_pkg`: FIFO owners out of CTRL. TX_SRC/RX_SNK moved
  from CTRL[12]/[13] to a new STREAM register at 0x05C ([0] TX_SRC, [1]
  RX_SNK); CTRL[13:12] are ignored and read 0, so a CTRL write (stop,
  restart, step, flush) never changes the owners. STREAM is locked like
  the L registers (EN = 1 or BUSY: ignored, FLAGS.CFG_LOCKED) and a write
  that changes an owner flushes that FIFO. `psm_regs`, `psm`, `psm_sbus`:
  parameter `STREAM_RST` (default 0, the old reset) sets its reset value;
  this chip's `psm_mem` uses 3 (the bridge owns both FIFOs).
- `psm_sbus`: MBIST hold. `psm` is reset by a flop of `!mbist_mode`
  (moved here from this chip's `psm_mem`); the bus ports and the wait
  counter stay on `rst_n`, and an access while held ends at once with an
  error response.

Notes for this chip (`src/psm/psm_mem.sv`, `u_psm0` and `u_psm1` in
`src/chip_core.sv`; see `src/psm/README.md`):
- 128-word IMEM and FIFOs: `R1W8T_Block_128x32_m2` for the IMEM and
  `R1W8T_Block_128x32_m1` for the TX/RX FIFOs (`PSM_SRAM_COLMUX = 2`,
  `PSM_FIFO_COLMUX = 1`).
- `WITH_MEMWIN = 0`: the stream ports serve the memory bridges.
- PSM0 16 pins (top pads 30-45), PSM1 8 pins (bottom pads 2-9), in ALT
  mode at the I/O cells. `pin_raw` and `clk_ext` are not connected.
- Held in reset while any of its macros is in MBIST mode; the bus port
  is not, and answers with errors meanwhile.
- `tools/psm`: the assembler and reference model (`tools/psm` of the
  source repo: `__init__`, `asm`, `isa`, `sim`, `models`) for `fw/psm`,
  `scripts/psm_header.py` and the `tb/psm_*_test.py` model tests.

Document references in the sources: `docs/SPEC.md` (`rtl/*.sv`; the
`tools/psm` docstrings say `src/psm/SPEC.md`) and `docs/rtl.md` are the
source repo's, not in this repo. The TRM's PSM chapter,
`docs/trm/sections/psm.adoc`, carries the chip's part of SPEC.md:

| Cited as | TRM (`psm.adoc`) |
|---|---|
| SPEC.md (whole) | the chapter |
| section 4 (memories), 4.2 (FIFO) | "FIFOs and stream ports" |
| sections 5-10 (core) | "Timing model", "Pins", "Instruction set", "Interrupts", "Control: ..." |
| section 7 (encoding), 7.2 (assembler) | "Instruction set", "Assembler" |
| sections 10-12 (registers, bus side) | "Registers" |
| 13.4 "Memories" (MBIST) | `docs/trm/sections/mbist.adoc` |
| docs/rtl.md (RX_OVERRUN etc.) | "FIFOs and stream ports", "Registers" |

The memory bridge is `docs/trm/sections/psm-bridge.adoc`.

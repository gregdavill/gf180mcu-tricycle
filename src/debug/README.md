# RISC-V debug

RISC-V Debug Specification 1.0 (ratified 2025-02-21; Sdext, Sdtrig) for
the SERV cores, on the chip's JTAG TAP: dmstatus.version 3, dtmcs.version
1, dcsr.debugver 4, tinfo.version 1. Works with stock OpenOCD (0.12 or
later: `openocd/tricycle.cfg`) and GDB. The implementation-defined values
are listed in the spec and the TRM (debug sections).

- `dbg_dtm.sv`: DTMCS (IR 0x10) and DMI (IR 0x11) in the TCK domain;
  requests cross to the core clock by toggle handshake.
- `dbg_dm.sv`: the debug module (core clock), shared by all harts.
- `dbg_sba.sv`: its system bus access (sbcs, sbaddress0, sbdata0), a
  master on the serial bus crossbar (`../sbus`) next to the cores and
  the DMA.
- `../servile/servile_dbg.sv`: per-hart logic, on the instruction fetch
  path only. A hart halts by not issuing its next instruction fetch;
  ebreak and triggers are caught there; while halted it can be made to
  execute an injected instruction. It also holds dcsr, the two triggers
  and tcontrol, as bit-serial CSRs: the hart's csr instructions reach
  them in step with SERV's bit counter (0x7A0-0x7BF, decoded in the
  forked `serv_decode.v`/`serv_top.v`), the debug module through the
  same port (32 cycles from/to data0).

The per-hart part is kept small (about 640 cells, 54 flops) and the work
is done in the shared debug module, bit serially where it can be, in the
spirit of SERV:

- Registers x1-x31 and mscratch/mtvec/mepc/mtval live in the register
  file at the top of the hart's SRAM: the debug module moves them a byte
  at a time through the SRAM byte port (shared with COREMEM) into an 8-bit
  buffer, and a bit at a time between the buffer and data0 (a shift
  register). The SRAM address is ~{slot, byte}: no address arithmetic.
- Everything else runs on the hart, by injected instructions. Moving the
  pc: the debug module writes the target into x0's slot of the register
  file (the hart never writes it, and x0 reads 0) and injects
  "jalr x0, 0(x0)" with the hart's `x0real` set, so that this one
  instruction reads x0 from the slot. Any 32-bit target (SRAM, ROM,
  GRAM, flash, PSRAM), no register clobbered, no adders. Without
  `x0real` the same jalr moves the hart to 0. A dpc write does this at
  once; dpc reads the halted hart's fetch address.
- Program buffer (2 words + implicit ebreak): the pc is saved in x0's
  slot, the hart is moved to 0, runs the words at 0 and 4 (so no
  half-word beats are needed), must end at 4 x words (else it trapped:
  cmderr 3) and goes back to the saved pc.
- One data register, no abstract memory access: OpenOCD uses the
  program buffer (the hart's own loads, stores, csrr) for CSRs other than
  the ones above, and for memory when it does not use system bus access.
- System bus access (`dbg_sba.sv`): the debug module's own crossbar
  master. sbaccess 8/16/32 (byte selects on writes; reads are word
  frames and the lane is rotated down), sbautoincrement, sbreadonaddr,
  sbreadondata, sbasize 32, sberror 2/3/4/7, sbbusyerror. It reaches
  every crossbar window (ROM, GRAM, COREMEM, the peripherals, flash and
  PSRAM through the PSM bridges) while the harts run, are halted or are
  held in reset; not a core's SRAM at 0 or its CLIC at 0xC000_0000 (not
  crossbar windows: sberror 2; use COREMEM for a held core's SRAM).
  While the system bus is in reset (ndmreset, watchdog) an access ends
  with sberror 7. The crossbar flags the debugger's frames (`s_dbg`):
  MAILBOX SEM reads do not take the semaphore, UART DATA reads do not
  clear RXV. PSM RXF reads still pop (psm_sbus
  does not get the flag). sbaddress0 is a
  parallel register (readable while busy), sbdata0 shifts with the
  frame; its register read data is registered (dbg_dm register stage).
  OpenOCD: `riscv set_mem_access sysbus progbuf` (`openocd/tricycle.cfg`).

Timing: a DMI request is decoded into one-hot flags the cycle after the
synchroniser and acted on and answered one cycle later (the DTM waits for
the acknowledge); the read data is an AND-OR under those flags. The
selected hart is a registered one-hot select (AND-OR muxes for the
per-hart inputs), its pc is registered, the program buffer words are
decoded (end, fence) when they are written. The system bus access
registers its own DMI read data.

Sizes (synthesis, gf180mcu_as_sc_mcu7t3v3): debug module about 2.4k cells
/ 266 flops, DTM about 550 cells, per hart about 640 cells / 54 flops
(before Debug 1.0). Debug 1.0 (CSR access from the hart, mcontrol6,
tcontrol, 32-bit tdata2) adds about 200 cells / 8 flops per hart
(servile_core incl. servile_dbg) and saves about 140 cells in the debug
module (bit-serial CSR moves).

## What works

- halt, resume, single step, `ebreak`/`c.ebreak` (dcsr.ebreakm)
- 2 triggers per hart (Sdtrig, mcontrol6, execute address match), on any
  pc: action 1 (hardware breakpoints, `hbreak`) and action 0 (breakpoint
  exception for M-mode software, with tcontrol mte/mpte); tdata1 WARL
  (unsupported values leave the trigger disabled)
- all GPRs and CSRs (through the program buffer where not abstract)
- memory through system bus access (cores running or halted, no side
  effects on MAILBOX SEM / UART DATA reads) and through the program
  buffer (a halted hart's own view: its SRAM, GDB `load`), any size
- `reset halt` (hart reset + halt on reset; every core at the boot ROM,
  0x4000_0000), ndmreset (whole chip except the debug logic; re-runs the
  boot; ndmresetpending until the reset is released), havereset for every
  hart reset (ndmreset, watchdog, hartreset, SYSCTL RUN, MBIST)

## Limits

- Program buffer: 32-bit instructions only, position independent (they
  run at 0 and 4); fence / fence.i are skipped (SERV decodes MISC-MEM
  like a load). A trap in the program buffer gives cmderr 3 and leaves
  mepc/mcause/mtval changed.
- A hart blocked on a bus access (e.g. PSM TXF full) does not halt until
  the access completes; hart reset recovers it.
- Harts held in reset by SYSCTL (not yet loaded by core 0's boot ROM)
  report unavailable. A halt request or halt-on-reset claims one: it
  leaves reset and halts at its first fetch (pc 0), so it can be
  inspected and loaded; resumed, it goes back into reset until SYSCTL
  releases it. On a blank chip: halt core 0 (parked in the ROM), load
  the cores, write SYSCTL RUN (0x4000F000) through core 0, set core 0's
  pc and resume.
- A 32-bit `ebreak` at an address with bit 1 set is not caught (GDB uses
  `c.ebreak` there); software breakpoints in the boot ROM are not
  possible, use `hbreak`.

## Tests

`make sim` runs, among others, `test_debug` (JTAG bit-banged from Python:
every feature above), `test_trigger_native` (action 0 triggers from M-mode,
tcontrol, illegal debug CSRs, havereset after watchdog/ndmreset), `test_debug_blank` (blank flash: load and start the
cores over JTAG), `test_cjtag` (the cJTAG bridge on the pads: activation,
IDCODE, BYPASS, DTMCS, a halt, reset escape), `test_sba` (system bus
access while the cores run, sizes, blocks, sberror/sbbusyerror, a halted
and a held core, ndmreset) and `test_openocd` (OpenOCD
over remote_bitbang against the simulation, then GDB: load, breakpoints, stepi; skipped without
openocd; set GDB to a RISC-V capable gdb, e.g.
`GDB=$(nix shell nixpkgs#gdb -c which gdb)`). `make test-sba` is a unit
test of the system bus access on the crossbar next to a busy core master.

# servile (forked)

Copied from SERV (https://github.com/olofk/serv, `servile/`) at commit
61ef8ea (2025-10-17), the same commit as the `ip/serv` submodule. Forked
here so the cores can get debug support (halt/step/breakpoints through the
instruction fetch path, debugger access through the data bus) and fetches
from the serial bus. SERV itself (`ip/serv/rtl`) is used unmodified, except for the
files forked here for the serial peripheral bus (`src/sbus`), the
access-fault trap and the CSRs.

Changes from upstream:
- `servile_rf_mem_if.v`: x0 reads as zero. Upstream zeroes reads of x31
  instead (`&` where `!(|...)` is meant), so x31 always reads 0 and x0
  reads whatever is in the SRAM.
- `servile_rf_mem_if.v`: the last byte of a word read is registered and
  the ack comes a cycle later, so the read data is all flops (the SRAM
  read port is registered on the falling edge).
- `servile_core.v` (from subservient's `subservient_core.v`): reset PC
  (the boot ROM is a serial bus target, `src/core/rom_sbus.sv`).
- `serv_bufreg2.v`, `serv_top.v` (from `ip/serv/rtl`): a serial port on
  the data buffer. `i_dbus_sh` shifts bufreg2 right with `i_dbus_sd` in at
  the top (store data leaves from `o_dbus_dat[0]`, load data comes in LSB
  first) while the core waits for a data bus ack; `i_dbus_ser` stops the
  ack's parallel load for such an access. One mux and an OR in bufreg2.
- `servile_mux.v`: external read data no longer goes through the mux (it
  arrives serially); the mux reports `o_ext` for `i_dbus_ser`.
- Data bus error (`serv_state.v`, `serv_csr.v`, `serv_top.v`
  `i_dbus_err`; `i_wb_err` on `servile_core`): an error in place of the
  ack ends the access with an access-fault trap, mcause 5 (load) / 7
  (store), mtval = the address. SERV only has the misaligned-access trap
  (4/6), decided at the end of the init stage; the error takes the same
  path from the bus cycle (the core is in the same state: waiting, counter
  stopped, address still in bufreg) and sets mcause bit 0. The processor
  knows no memory map: the bus decides (`src/sbus`). Local SRAM
  accesses never error.
- Constant CSRs (`serv_decode.v`, `serv_csr.v`, `serv_state.v`,
  `serv_top.v`): SERV decodes only CSR address bits 26/22/21/20, so
  mhartid read mie and misa read mtvec. The decoder now also registers
  bit 31 (csr_addr[11]): every 0x8xx-0xFxx CSR is read-only and reads 0,
  except mhartid (0xF14, the `HARTID` parameter); misa (0x301) reads
  0x4000_0104 (RV32IC) and mip (0x344) reads MTIP (bit 7) = the
  interrupt line. None of them writes anything, so the counters
  (0xC00-0xC02) no longer alias mstatus/mtvec/mcause. The constants
  shift out with the bit counter (cnt0-3, 2/8/30, 7). mie reads back
  MTIE: upstream it read 0, so `csrr mie` (and `csrs mie` read-modify
  -write sequences) cleared it.
- Instruction fetch from the serial bus (`servile.v`,
  `servile_arbiter.v`, `servile_mux.v`): the I/D arbiter now comes
  before the mux, so fetches with adr[31:30] != 0 go to the extension
  port like data accesses (`o_wb_ext_ifetch` marks them, sel reads
  4'hf). `sbus_master` collects the response in a 32-bit register (the
  core's data buffer cannot take it) that drives the ibus read data.
  SERV never has a fetch and a data access pending together (the arbiter
  checks it in simulation). Fetches with adr[31:30] = 0 read the SRAM,
  aliased every 512 bytes.
- `serv_ctrl.v` (from `ip/serv/rtl`): mret keeps pc bit 1. Upstream
  clears bits 1:0 of every pc that comes from a CSR (mtvec on a trap,
  mepc on mret), so an mret to a 2-byte aligned address (a trap or an
  interrupt at a compressed or misaligned instruction, or a handler that
  adds 4 to mepc of a 4-byte instruction at such an address) went to
  mepc - 2 and executed a wrong instruction. Found with the ROM's M
  emulation (cocotb `test_rom_m_emul`).
- Instruction access fault (`serv_top.v`, `serv_csr.v`,
  `servile_dbg.sv`): a fetch error (no target, outside the regions, the
  core-local region) acks the fetch with an error flag. The instruction
  it belongs to (also when it is the first half of a misaligned 32-bit
  instruction) is replaced by ebreak, which traps with mcause 1 instead
  of 3; mepc = mtval = its pc. ebreakm does not catch it.
- M extension (`serv_top.v`, `serv_csr.v`): OP with funct7 0000001
  (mul, div, rem, ...) is an illegal instruction. It is replaced by
  ebreak like a fetch fault and traps with mcause 2 (mtval = the pc).
  There are no compressed M instructions, so RVC is unaffected.
- `wfi` (0x10500073), which SERV would execute as ebreak, is replaced by
  a nop (addi x0, x0, 0): five gated bits.
- Debug CSRs (`serv_decode.v`, `serv_top.v`, `serv_state.v`,
  `serv_csr.v`): csr_addr[11:5] = 0x7A0 >> 5 is registered as one bit
  (plus csr_addr[4]); those CSRs touch nothing in SERV and go bit serially
  to `servile_dbg.sv` (o_dbg_csr_*, SERV's bit position o_cnt_pos, the
  read bit ORed into the CSR output). At fetch, serv_top turns the
  unimplemented ones in 0x7A0-0x7BF, and dcsr/dpc outside Debug Mode, into
  an illegal instruction (as the M extension), and an action 0 trigger
  (i_dbg_bkpt) into ebreak (mcause 3; it has priority over the access
  fault and illegal instruction). o_dbg_trap / o_dbg_mret (trap taken,
  mret, at cnt_done) drive tcontrol.
- Debug for an external pc: triggers compare the whole pc; the debug module
  moves the pc through x0's register-file slot (`servile_rf_mem_if.v`
  `i_x0real`, `src/debug/README.md`).

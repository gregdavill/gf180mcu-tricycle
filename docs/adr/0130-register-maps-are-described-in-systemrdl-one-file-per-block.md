# 0130. Register maps are described in SystemRDL, one file per block

Status: Accepted (2026-12-14)

## Context

The register maps existed only as AsciiDoc tables in docs/common/regs, written by hand from the RTL, and as the base addresses in fw/lib/soc_map.h. No tool could read them: there was no machine-readable map for headers, register-model generation or a debugger's register view, and nothing checked the tables against each other.

## Decision

- rdl/ holds SystemRDL 2.0: one file per block, each a single top-level addrmap named after the file (uart.rdl defines addrmap uart), and rdl/tricycle.rdl, which includes the blocks and places them in the address map one core sees: the core SRAM at 0, the 16 register windows from 0x4000_0000, the flash and PSRAM memory windows at 0x8000_0000 and 0x8100_0000, and the core-local CLIC at 0xC000_0000.
- The files follow the PeakRDL style guide and best practices: 4-space indent, lowercase type and instance names, UPPER_CASE parameters, no prefixes that repeat the parent, no reserved fields, `default sw`/`hw` only inside a register, all definitions inside the block's addrmap. The comment ratchet covers .rdl: the text goes in `name` and `desc`, multi-line descs at the indent of the `desc` line.
- Blocks with more than one instance take parameters instead of copies: gpio (GPIO_NUM, PU_RESET, ALT_RESET; GPIO A 32 pins, GPIO B 20) and psm (DBG, PINS; PSM1 has no DBG_* registers and 8 pins). Channels are regfile arrays (dma ch[2], timer ch[4]); repeated registers are arrays (clic src[32], mailbox msg[3] and sem[8], gpio irq_cfg[32]).
- Memories are external mem: the PSM IMEM, the core SRAM (code and register file), the boot ROM, GRAM and COREMEM windows, the flash and the PSRAM. The ROM and GRAM windows show their 2 KB repeat as a second instance, mirror, at 0x800.
- Set, clear and toggle registers (GPIO OUT_SET, TIMER CTRL_SET, MAILBOX SET) are separate registers with onwrite = woset, woclr or wot; their desc says which register they act on. Fields with read or write side effects carry swacc or swmod.
- dm.rdl holds the debug module registers at byte offset = DMI address x 4. They are reached by DMI scans, not by the core bus, so tricycle.rdl does not place them. The JTAG data registers, the MBIST scan registers and the core CSRs are not described in SystemRDL.
- scripts/rdl_check.py (make rdl-check, and a CI job) compiles every file with systemrdl-compiler and checks each block against its docs/common/regs tables, in both directions: every register, offset, field bit range, field name, access and reset, and no register missing from the docs. It also checks tricycle.rdl's base addresses against fw/lib/soc_map.h.

## Consequences

A register change now touches the RTL, the AsciiDoc tables and the RDL, and make rdl-check fails until the RDL and the tables agree. The AsciiDoc tables stay hand-written; generating them, the C headers or a UVM/cocotb register model from the RDL is possible with PeakRDL but not done. Access types that SystemRDL has no word for (PSM "L", writable only while the state machine is stopped; reads that pop a FIFO) are stated in desc. The hw properties describe the hardware's side of each field for readers; no RTL is generated from them.

## Source

rdl/*.rdl, scripts/rdl_check.py, Makefile (rdl-check), .github/workflows/ci.yml (systemrdl), flake.nix (systemrdl-compiler), scripts/lint_comments.py (.rdl)

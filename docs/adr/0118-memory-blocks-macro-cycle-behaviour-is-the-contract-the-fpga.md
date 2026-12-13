# 0118. Memory blocks: macro cycle behaviour is the contract, the FPGA model keeps the same cycles, unsupported sizes fail at elaboration

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The MBIST harness and functional logic both see sram_r1w / rom_block (c4m-flexmem macros R1W8T_Block_<D>x<W>, ROM_<D>x<W>, a via1 mask ROM).

## Decision

Port 1: ce1 = 1 makes the rising clk1 edge an access; q1 shows the word at the address of the last access (the new word after a write) from that edge until the next access. Port 2 and the ROM: ce = 1 makes the rising edge a read; the word is in q from the falling edge after that edge, held until the next read. clk1/clk2 (clk) are free-running; the macro gates them internally from ce. ROM contents: INIT_FILE (one hex word per line, $readmemh); empty uses the macro model's default image ROM_<D>x<W>.hex in the simulator's working directory; in silicon the contents are the via patch (rom_patch.py). The FPGA (FPGA defined) models replace the macro and keep the cycle behaviour, except that their port 2 / ROM q appears at the read edge, earlier than the macro's falling edge; port 1 has a registered address, write-first. A port 2 read of the word port 1 writes in the same cycle returns the old word in the FPGA model; on the macro it is undefined. One macro is generated per size (gf180-flexmem-dp out/sram_r1w8t_<D>x<W>, out/rom_<D>x<W>); a size without a macro fails at elaboration on the missing module name (R1W8T_Block_unsupported_size, ROM_unsupported_size). COLMUX 2 / 1 select the _m2 / _m1 macro (2:1 / no column mux) where one exists.

## Consequences

Adding a size needs a macro and a new branch. Code relying on same-cycle write/read of one word on both ports is not portable between FPGA and macro.

## Source

Src/mbist/sram_r1w.sv, src/mbist/rom_block.sv (FPGA branches, R1W_MACRO / ROM_MACRO)

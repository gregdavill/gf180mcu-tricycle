/*
 * xip.ld: a core program executed in place from the boot flash, at
 * flash offset 0x400 (bus address 0x8000_0400). Data, bss and stack are
 * in the core's SRAM (0x000-0x16F); crt0.S copies .data from the flash.
 *
 * Place the binary (objcopy -O binary) with
 *   scripts/mkflash.py --at 0x400=prog.bin ... CORE@0x80000400
 * The --at offset must equal ORIGIN(FLASH) - 0x8000_0000. For the PSRAM,
 * use ORIGIN = 0x8100_0000 + offset; a loader must copy the code there
 * first.
 *
 * SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0
 */

OUTPUT_ARCH(riscv)
ENTRY(_start)

MEMORY {
    FLASH (rx) : ORIGIN = 0x80000400, LENGTH = 0x00FFFC00
    SRAM  (rw) : ORIGIN = 0x00000000, LENGTH = 0x170
}

SECTIONS {
    .text : {
        *(.text.start)
        *(.text .text.*)
        *(.rodata .rodata.* .srodata .srodata.*)
        . = ALIGN(4);
    } > FLASH
    .data : ALIGN(4) {
        __data_start = .;
        *(.data .data.* .sdata .sdata.*)
        . = ALIGN(4);
        __data_end = .;
    } > SRAM AT > FLASH
    __data_load = LOADADDR(.data);
    .bss (NOLOAD) : ALIGN(4) {
        __bss_start = .;
        *(.bss .bss.* .sbss .sbss.* COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > SRAM
    __stack_top = ORIGIN(SRAM) + LENGTH(SRAM);
    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) *(.eh_frame*) }
}

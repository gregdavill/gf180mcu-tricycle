/*
 * sram.ld: a core program in its own SRAM (local address 0), loaded by
 * the boot ROM from a flash record. 0x170-0x1FF holds the CSRs and the
 * register file, so the program, its data and its stack share
 * 0x000-0x16F: an image that does not fit fails to link ("region `SRAM'
 * overflowed"). The stack grows down from 0x170; its size is not checked.
 *
 * Entry: _start at 0 (crt0.S, section .text.start, or an assembly
 * program's first instruction in .text).
 *
 * SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0
 */

OUTPUT_ARCH(riscv)
ENTRY(_start)

MEMORY {
    SRAM (rwx) : ORIGIN = 0x00000000, LENGTH = 0x170
}

SECTIONS {
    .text : {
        *(.text.start)
        *(.text .text.*)
        *(.rodata .rodata.* .srodata .srodata.*)
    } > SRAM
    .data : ALIGN(4) {
        __data_start = .;
        *(.data .data.* .sdata .sdata.*)
        . = ALIGN(4);
        __data_end = .;
    } > SRAM
    /* the boot ROM loads .data with the image: nothing to copy */
    __data_load = __data_start;
    .bss (NOLOAD) : ALIGN(4) {
        __bss_start = .;
        *(.bss .bss.* .sbss .sbss.* COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > SRAM
    __stack_top = ORIGIN(SRAM) + LENGTH(SRAM);
    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) *(.eh_frame*) }
}

/*
 * crt0.S: C start-up for sram.ld and xip.ld. Sets sp, copies .data from
 * its load address (xip.ld: the flash; sram.ld: already in place, the
 * copy is skipped), clears .bss, calls main(); if main returns, the core
 * stays in a loop. No interrupts, no global pointer (link without
 * relaxation of gp: sram.ld/xip.ld do not define __global_pointer$).
 *
 * SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0
 */

        .section .text.start, "ax"
        .globl  _start
_start: la      sp, __stack_top
        la      a0, __data_load
        la      a1, __data_start
        la      a2, __data_end
        beq     a0, a1, 2f          /* sram.ld: .data is in place */
1:      bgeu    a1, a2, 2f
        lw      t0, 0(a0)
        sw      t0, 0(a1)
        addi    a0, a0, 4
        addi    a1, a1, 4
        j       1b
2:      la      a1, __bss_start
        la      a2, __bss_end
3:      bgeu    a1, a2, 4f
        sw      zero, 0(a1)
        addi    a1, a1, 4
        j       3b
4:      call    main
5:      j       5b

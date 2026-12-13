/* SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0 */

        .section .text.__mulsi3, "ax"
        .globl  __mulsi3
        .type   __mulsi3, @function
__mulsi3:
        mv      a2, a0
        li      a0, 0
1:      andi    a3, a1, 1
        beqz    a3, 2f
        add     a0, a0, a2
2:      srli    a1, a1, 1
        slli    a2, a2, 1
        bnez    a1, 1b
        ret
        .size   __mulsi3, . - __mulsi3

        .section .text.__udivsi3, "ax"
        .globl  __udivsi3
        .type   __udivsi3, @function
__udivsi3:
        li      a2, 0
        li      a3, 32
1:      srli    a4, a0, 31
        slli    a2, a2, 1
        or      a2, a2, a4
        slli    a0, a0, 1
        bltu    a2, a1, 2f
        sub     a2, a2, a1
        ori     a0, a0, 1
2:      addi    a3, a3, -1
        bnez    a3, 1b
        mv      a1, a2
        ret
        .size   __udivsi3, . - __udivsi3

        .section .text.__umodsi3, "ax"
        .globl  __umodsi3
        .type   __umodsi3, @function
__umodsi3:
        mv      t1, ra
        jal     __udivsi3
        mv      a0, a1
        jr      t1
        .size   __umodsi3, . - __umodsi3

        .section .text.__divsi3, "ax"
        .globl  __divsi3
        .type   __divsi3, @function
__divsi3:
        mv      t1, ra
        xor     t2, a0, a1
        j       __divmod_abs
        .size   __divsi3, . - __divsi3

        .section .text.__modsi3, "ax"
        .globl  __modsi3
        .type   __modsi3, @function
__modsi3:
        mv      t1, ra
        mv      t2, a0
        jal     __divmod_abs1
        mv      a0, a1
        bgez    t2, 1f
        neg     a0, a0
1:      jr      t1
        .size   __modsi3, . - __modsi3

        .section .text.__divmod_abs, "ax"
__divmod_abs:
        jal     __divmod_abs1
        bgez    t2, 1f
        neg     a0, a0
1:      jr      t1
__divmod_abs1:
        bgez    a0, 1f
        neg     a0, a0
1:      bgez    a1, 2f
        neg     a1, a1
2:      j       __udivsi3

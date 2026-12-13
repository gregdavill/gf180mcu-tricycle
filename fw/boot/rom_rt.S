/* SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0 */

#define W_MASK  0x0000FDE2
#define RF_X0   0x1FC

#include "soc_map.h"
#define PSM1_BR PSM1_BR_BASE
#define MBOX    MBOX_BASE
#define UART    UART_BASE
#define GPIOA   GPIOA_BASE
#define FL_SEM  (MBOX + 0x80 + 4 * 7)

    .section .text.rom_rt, "ax"

    .balign 4
    .globl  trap
trap:
    .option push
    .option norvc
    csrw    mscratch, t0
    j       rom_trap_m
    nop
    .option pop
    csrr    t0, mscratch
    j       park

    .globl  rom_trap_m
rom_trap_m:
    csrr    t0, mcause
    addi    t0, t0, -2
    bnez    t0, tm_fallback
    addi    t0, sp, -64
    sw      s0, 32(t0)
    mv      s0, t0
    sw      ra, 4(s0)
    sw      t1, 24(s0)
    sw      t2, 28(s0)
    sw      a0, 40(s0)
    sw      a1, 44(s0)
    sw      a2, 48(s0)
    sw      a3, 52(s0)
    sw      a4, 56(s0)
    sw      a5, 60(s0)
    csrr    a0, mscratch
    sw      a0, 20(s0)
    csrr    a1, mepc
    lhu     a0, 0(a1)
    lhu     a1, 2(a1)
    slli    a1, a1, 16
    or      a0, a0, a1
    sw      a0, 0(s0)
    li      a1, 1
    sw      a1, 8(s0)
    andi    a2, a0, 0x7f
    addi    a2, a2, -0x33
    bnez    a2, tm_out
    srli    a2, a0, 25
    bne     a2, a1, tm_out
    srli    a2, a0, 15
    jal     tm_getreg
    sw      a2, 12(s0)
    lw      a2, 0(s0)
    srli    a2, a2, 20
    jal     tm_getreg
    mv      a1, a2
    sw      a1, 16(s0)
    lw      a0, 12(s0)
    lw      a5, 0(s0)
    srli    a5, a5, 12
    andi    a5, a5, 7
    beqz    a5, tm_mul
    addi    a4, a5, -4
    bltz    a4, tm_mulh
    bnez    a1, 1f
    andi    a4, a5, 2
    bnez    a4, tm_rd
    li      a0, -1
    j       tm_rd
1:  beqz    a4, 2f
    addi    a4, a4, -1
    beqz    a4, 3f
    addi    a4, a4, -1
    beqz    a4, 4f
    jal     __umodsi3
    j       tm_rd
2:  jal     __divsi3
    j       tm_rd
3:  jal     __udivsi3
    j       tm_rd
4:  jal     __modsi3
    j       tm_rd
tm_mul:
    jal     __mulsi3
    j       tm_rd

tm_mulh:
    mv      a2, a0
    li      a3, 0
    li      a0, 0
    li      a4, 0
1:  andi    t2, a1, 1
    beqz    t2, 2f
    add     a0, a0, a2
    sltu    t2, a0, a2
    add     a4, a4, a3
    add     a4, a4, t2
2:  srli    t2, a2, 31
    slli    a3, a3, 1
    or      a3, a3, t2
    slli    a2, a2, 1
    srli    a1, a1, 1
    bnez    a1, 1b
    lw      a2, 12(s0)
    lw      a3, 16(s0)
    li      t1, 3
    beq     a5, t1, 3f
    bgez    a2, 2f
    sub     a4, a4, a3
2:  li      t1, 1
    bne     a5, t1, 3f
    bgez    a3, 3f
    sub     a4, a4, a2
3:  mv      a0, a4

tm_rd:
    lw      a2, 0(s0)
    srli    a2, a2, 7
    jal     tm_regaddr
    beqz    a2, 2f
    mv      a1, a2
    beqz    a3, 1f
    mv      a2, a0
    jal     tm_bswap
    mv      a0, a2
1:  sw      a0, 0(a1)
2:  csrr    a1, mepc
    addi    a1, a1, 4
    csrw    mepc, a1
    lw      a1, 20(s0)
    csrw    mscratch, a1
    sw      zero, 8(s0)
tm_out:
    lw      ra, 4(s0)
    lw      t1, 24(s0)
    lw      t2, 28(s0)
    lw      a0, 40(s0)
    lw      a1, 44(s0)
    lw      a2, 48(s0)
    lw      a3, 52(s0)
    lw      a4, 56(s0)
    lw      a5, 60(s0)
    lw      t0, 8(s0)
    lw      s0, 32(s0)
    bnez    t0, tm_fallback
    csrr    t0, mscratch
    mret
tm_fallback:
    csrr    t0, mtvec
    andi    t0, t0, -4
    addi    t0, t0, 12
    jr      t0

tm_getreg:
    mv      a4, ra
    jal     tm_regaddr
    mv      ra, a4
    beqz    a2, 1f
    lw      a2, 0(a2)
    bnez    a3, tm_bswap
1:  ret

tm_regaddr:
    andi    a2, a2, 31
    beqz    a2, 2f
    li      a3, W_MASK
    srl     a3, a3, a2
    andi    a3, a3, 1
    slli    a2, a2, 2
    beqz    a3, 1f
    add     a2, a2, s0
    li      a3, 0
    ret
1:  li      a3, RF_X0
    sub     a2, a3, a2
    li      a3, 1
2:  ret

tm_bswap:
    andi    a3, a2, 0xff
    srli    a2, a2, 8
    slli    a3, a3, 8
    andi    t2, a2, 0xff
    or      a3, a3, t2
    srli    a2, a2, 8
    slli    a3, a3, 8
    andi    t2, a2, 0xff
    or      a3, a3, t2
    srli    a2, a2, 8
    slli    a3, a3, 8
    or      a2, a3, a2
    ret

    .globl  memcpy
memcpy:
    mv      a3, a0
1:  beqz    a2, 2f
    lbu     a4, 0(a1)
    sb      a4, 0(a3)
    addi    a1, a1, 1
    addi    a3, a3, 1
    addi    a2, a2, -1
    j       1b
2:  ret

    .globl  memset
memset:
    add     a2, a2, a0
    mv      a3, a0
1:  beq     a3, a2, 2f
    sb      a1, 0(a3)
    addi    a3, a3, 1
    j       1b
2:  ret

fl_bits:
1:  beqz    a2, 3f
    addi    a2, a2, -1
    li      t2, 32
    bne     t4, t2, 2f
    sw      t3, 0x10(t1)
    lui     t2, 0x10
    or      t2, t2, t5
    addi    t2, t2, 31
    sw      t2, 0x14(t1)
    lui     t5, 0x20
    li      t4, 0
2:  srl     t2, a0, a2
    andi    t2, t2, 1
    slli    t3, t3, 1
    or      t3, t3, t2
    addi    t4, t4, 1
    j       1b
3:  jr      t0

    .globl  rom_flash_cmd
rom_flash_cmd:
    li      t1, PSM1_BR
    li      t3, 0
    li      t4, 0
    li      t5, 0
    slli    t6, a2, 3
    li      a2, 8
    jal     t0, fl_bits
    mv      a0, a1
    mv      a2, t6
    jal     t0, fl_bits
    mv      a0, a6
    srli    a2, a7, 8
    andi    a2, a2, 1
    slli    a2, a2, 3
    jal     t0, fl_bits
    li      a0, 0
    andi    a2, a7, 0xff
    jal     t0, fl_bits
1:  beqz    a4, 2f
    lbu     a0, 0(a3)
    li      a2, 8
    jal     t0, fl_bits
    addi    a3, a3, 1
    addi    a4, a4, -1
    j       1b
2:  li      t2, 32
    sub     t2, t2, t4
    sll     t3, t3, t2
    sw      t3, 0x10(t1)
    slli    a5, a5, 11
    or      a5, a5, t5
    add     a5, a5, t4
    addi    a5, a5, -1
    sw      a5, 0x14(t1)
    lw      a0, 0x18(t1)
    ret

fl_dev:
    bnez    a0, 1f
    la      a0, rom_flash_default
1:  ret

    .globl  rom_flash_read_id
rom_flash_read_id:
    mv      t0, ra
    jal     fl_dev
    mv      ra, t0
    lbu     a0, 7(a0)
    li      a5, 3
    j       fl_simple
    .globl  rom_flash_read_status
rom_flash_read_status:
    mv      t0, ra
    jal     fl_dev
    mv      ra, t0
    lbu     a0, 1(a0)
    li      a5, 1
fl_simple:
    li      a2, 0
    li      a4, 0
    li      a7, 0
    j       rom_flash_cmd

    .globl  rom_flash_wait_busy
rom_flash_wait_busy:
    addi    sp, sp, -16
    sw      ra, 12(sp)
    sw      s0, 8(sp)
    sw      s1, 4(sp)
    jal     fl_dev
    mv      s0, a0
    lw      s1, 16(s0)
1:  lbu     a0, 1(s0)
    li      a5, 1
    jal     fl_simple
    lbu     t1, 2(s0)
    and     a0, a0, t1
    lbu     t1, 3(s0)
    bne     a0, t1, 2f
    addi    s1, s1, -1
    bnez    s1, 1b
    li      a0, -1
    j       3f
2:  li      a0, 0
3:  lw      ra, 12(sp)
    lw      s0, 8(sp)
    lw      s1, 4(sp)
    addi    sp, sp, 16
    ret

fl_write:
    addi    sp, sp, -32
    sw      ra, 28(sp)
    sw      s0, 24(sp)
    sw      s1, 20(sp)
    sw      s2, 16(sp)
    sw      s3, 12(sp)
    sw      s4, 8(sp)
    mv      s0, a0
    mv      s1, a1
    mv      s2, a2
    mv      s3, a3
    mv      s4, a4
    li      t1, FL_SEM
1:  lw      t2, 0(t1)
    andi    t2, t2, 1
    bnez    t2, 1b
    lbu     a0, 0(s0)
    li      a5, 0
    jal     fl_simple
    mv      a0, s1
    mv      a1, s2
    lbu     a2, 6(s0)
    mv      a3, s3
    mv      a4, s4
    li      a5, 0
    li      a7, 0
    jal     rom_flash_cmd
    mv      a0, s0
    jal     rom_flash_wait_busy
    li      t1, FL_SEM
    sw      zero, 0(t1)
    lw      ra, 28(sp)
    lw      s0, 24(sp)
    lw      s1, 20(sp)
    lw      s2, 16(sp)
    lw      s3, 12(sp)
    lw      s4, 8(sp)
    addi    sp, sp, 32
    ret

    .globl  rom_flash_erase
rom_flash_erase:
    mv      t0, ra
    jal     fl_dev
    mv      ra, t0
    beqz    a2, fl_earg
    li      t2, -1
    sll     t2, t2, a2
    not     t2, t2
    and     t2, t2, a1
    bnez    t2, fl_earg
    addi    t1, a0, 8
    addi    a3, a0, 11
1:  beq     t1, a3, fl_earg
    lbu     t2, 0(t1)
    addi    t1, t1, 1
    bne     t2, a2, 1b
    lbu     t1, 2(t1)
    mv      a2, a1
    mv      a1, t1
    li      a3, 0
    li      a4, 0
    j       fl_write
fl_earg:
    li      a0, -2
    ret

    .globl  rom_flash_program
rom_flash_program:
    addi    sp, sp, -32
    sw      ra, 28(sp)
    sw      s0, 24(sp)
    sw      s1, 20(sp)
    sw      s2, 16(sp)
    sw      s3, 12(sp)
    jal     fl_dev
    mv      s0, a0
    mv      s1, a1
    mv      s2, a2
    mv      s3, a3
    li      a0, 0
1:  beqz    s3, 3f
    lbu     t1, 5(s0)
    li      t2, 1
    sll     t2, t2, t1
    addi    t1, t2, -1
    and     t1, t1, s1
    sub     a4, t2, t1
    bgeu    s3, a4, 2f
    mv      a4, s3
2:  sub     s3, s3, a4
    sw      a4, 8(sp)
    mv      a0, s0
    lbu     a1, 4(s0)
    mv      a2, s1
    mv      a3, s2
    jal     fl_write
    lw      a4, 8(sp)
    add     s1, s1, a4
    add     s2, s2, a4
    beqz    a0, 1b
3:  lw      ra, 28(sp)
    lw      s0, 24(sp)
    lw      s1, 20(sp)
    lw      s2, 16(sp)
    lw      s3, 12(sp)
    addi    sp, sp, 32
    ret

    .globl  rom_uart_init
rom_uart_init:
    li      t1, GPIOA
    li      t2, 3
    sw      t2, 0x8C(t1)
    beqz    a0, 1f
    li      t1, UART
    sw      a0, 0x0C(t1)
1:  ret

    .globl  rom_putc
rom_putc:
    li      t1, UART
1:  lw      t2, 4(t1)
    andi    t2, t2, 1
    beqz    t2, 1b
    sw      a0, 0(t1)
    ret

    .globl  rom_puts
rom_puts:
    mv      a1, a0
    mv      t0, ra
1:  lbu     a0, 0(a1)
    beqz    a0, 2f
    jal     rom_putc
    addi    a1, a1, 1
    j       1b
2:  jr      t0

    .globl  rom_getc
rom_getc:
    mv      t0, ra
1:  jal     rom_getc_nb
    bltz    a0, 1b
    jr      t0
    .globl  rom_getc_nb
rom_getc_nb:
    li      t1, UART
    lw      a0, 4(t1)
    andi    a0, a0, 4
    addi    a0, a0, -4
    bnez    a0, 1f
    lw      a0, 0(t1)
    andi    a0, a0, 0xff
    ret
1:  li      a0, -1
    ret

#define ENTRY(name) rom_tab_##name: j name

    .section .romtab, "ax"
    .option push
    .option norvc
    .globl  rom_flash_default
rom_flash_default:
    .byte   0x06, 0x05, 0x01, 0x01
    .byte   0x02, 8, 3, 0x9F
    .byte   12, 15, 16
    .byte   0x20, 0x52, 0xD8
    .byte   0, 0
    .word   0x4000

    .globl  rom_header
rom_header:
    .word   0x4D4F5254
    .word   (1 << 16) | ((rom_tab_end - rom_tab) / 4)
rom_tab:
    ENTRY(rom_trap_m)
    ENTRY(__mulsi3)
    ENTRY(__divsi3)
    ENTRY(__udivsi3)
    ENTRY(__modsi3)
    ENTRY(__umodsi3)
    ENTRY(memcpy)
    ENTRY(memset)
    ENTRY(rom_flash_init)
    ENTRY(rom_flash_cmd)
    ENTRY(rom_flash_read_id)
    ENTRY(rom_flash_read_status)
    ENTRY(rom_flash_wait_busy)
    ENTRY(rom_flash_erase)
    ENTRY(rom_flash_program)
    ENTRY(rom_uart_init)
    ENTRY(rom_putc)
    ENTRY(rom_getc)
    ENTRY(rom_getc_nb)
    ENTRY(rom_puts)
rom_tab_end:
    .option pop

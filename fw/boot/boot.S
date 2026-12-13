#include "psm_flash.h"
#include "soc_map.h"

#define PSM1        PSM1_BASE
#define PSM1_BR     PSM1_BR_BASE
#define FLASH       FLASH_BASE
#define SYSCTL      SYSCTL_BASE
#define COREMEM     COREMEM_BASE
#define MBOX        MBOX_BASE
#define MAGIC       0x54434230

#define RUN         0x00
#define INFO        0x04
#define RUN_CLR     0x0C
#define BOOT        0x14

    .section .text.start
    .globl _start
_start:
    la      t0, trap
    csrw    mtvec, t0
    csrr    s7, mhartid
    li      s8, SYSCTL
    bnez    s7, entry
    lw      t0, BOOT(s8)
    bnez    t0, entry

    lw      s9, INFO(s8)
    li      s10, 1
    sll     s10, s10, s9
    addi    s10, s10, -1
    la      t0, blank
    csrw    mtvec, t0
    jal     rom_flash_init
    li      s1, FLASH
    lw      a0, 0(s1)
    li      t1, MAGIC
    bne     a0, t1, blank
    lw      s3, 4(s1)
    andi    s3, s3, 0xff
    lw      s2, 8(s1)
    addi    s1, s1, 12
    li      s11, MBOX

record:
    beqz    s3, done
    lw      a0, 0(s1)
    addi    s1, s1, 4
    srli    s4, a0, 24
    slli    s5, a0, 16
    srli    s5, s5, 16
    slli    t0, s4, 2
    add     t0, t0, s11
    li      t1, 0
    slli    t2, a0, 8
    bgez    t2, 1f
    lw      t1, 0(s1)
    addi    s1, s1, 4
1:  sw      t1, 0(t0)
    li      s6, 0
    beqz    s4, copy
    li      s6, COREMEM
    slli    t0, s4, 9
    add     s6, s6, t0
    .balign 4
copy:
    beqz    s5, next
    lw      a0, 0(s1)
    addi    s1, s1, 4
    sw      a0, 0(s6)
    addi    s6, s6, 4
    addi    s5, s5, -4
    j       copy
next:
    addi    s3, s3, -1
    j       record

done:
    la      t0, trap
    csrw    mtvec, t0
    li      t0, 1
    sw      t0, BOOT(s8)
    and     t0, s2, s10
    sw      t0, RUN(s8)
    andi    t0, t0, 1
    beqz    t0, blank
entry:
    li      t0, MBOX
    slli    t1, s7, 2
    add     t0, t0, t1
    lw      t0, 0(t0)
    jr      t0

    .balign 4
blank:
    j       blank

    .globl  park
park:
    csrr    t0, mhartid
    li      t1, 1
    sll     t1, t1, t0
    li      t0, SYSCTL
    sw      t1, RUN_CLR(t0)
1:  j       1b

    .globl  rom_flash_init
rom_flash_init:
    li      a1, PSM1
    li      t0, 0x18
    sw      t0, 0(a1)
    la      a0, psm_prog
    addi    a1, a1, 0x400
    li      a2, PSM_FLASH_WORDS
    .balign 4
1:  lw      t0, 0(a0)
    sw      t0, 0(a1)
    addi    a0, a0, 4
    addi    a1, a1, 4
    addi    a2, a2, -1
    bnez    a2, 1b
    la      a0, psm_cfg
2:  lw      t0, 0(a0)
    beqz    t0, 3f
    lw      t1, 4(a0)
    sw      t1, 0(t0)
    addi    a0, a0, 8
    j       2b
3:  ret

    .balign 4
psm_cfg:
    .word   PSM1 + 0x20, 127 << 8 | PSM_FLASH_START << 16
    .word   PSM1 + 0x24, 0x3 | 1 << 24
    .word   PSM1 + 0x28, 2 | 3 << 5 | 3 << 10 | 2 << 15 | 3 << 20
    .word   PSM1 + 0x2c, 1 | 0 << 5 | 3 << 20 | 2 << 24
    .word   PSM1 + 0x54, 0x3c
    .word   PSM1 + 0x5c, 0x3
    .word   PSM1 + 0x00, 0x1
    .word   PSM1_BR + 0x04, 0x1
    .word   PSM1_BR + 0x00, 0x3
    .word   0
psm_prog:
    .word   PSM_FLASH_PROG

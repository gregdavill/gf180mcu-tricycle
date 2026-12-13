# 0041. muldiv.S supplies the libgcc multiply and divide routines GCC calls for rv32ic

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

GCC calls these for rv32ic (no M extension). The toolchain used (nixpkgs riscv64-none-elf) has no rv32 libgcc, so the link fails without them.

## Decision

Shift-and-add multiply and restoring (shift-and-subtract) division, one bit per iteration: small rather than fast. Each routine is in its own section so `--gc-sections` drops the unused ones. Only a0-a4, t1, t2 and ra are used (caller-saved). Division by zero follows the M extension: unsigned quotient 0xFFFF_FFFF and remainder a0; signed quotient -1 for a0 >= 0, else 1; remainder a0. INT_MIN / -1 gives INT_MIN, remainder 0. `__udivsi3` also leaves a0 % a1 in a1, which `__umodsi3` and `__modsi3` use. Built with -march=rv32ic -mabi=ilp32.

## Consequences

The ROM jump table and the M emulation (rom_rt.S) call these routines, so their register use (a0-a4, t1, t2) and the zero-divisor results are part of the ROM interface (the emulation must give the M extension results).

## Source

fw/lib/muldiv.S (__mulsi3, __udivsi3, __umodsi3, __divsi3, __modsi3, __divmod_abs)

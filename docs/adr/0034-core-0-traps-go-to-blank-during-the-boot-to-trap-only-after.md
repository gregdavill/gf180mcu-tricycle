# 0034. Core 0 traps go to `blank` during the boot, to `trap` only after it

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

`_start` sets mtvec to `trap` (fw/boot/rom_rt.S), so a trap in a released core is an M-extension emulation or, for anything else, a hold through `park` (SYSCTL RUN_CLR of its own bit). Core 0 itself runs the boot code, and a trap there must not go to `park`, which would hold core 0 (the comments say only: traps from here wait for a debugger).

## Decision

Before `rom_flash_init` core 0 writes mtvec = `blank` (comment: "traps from here: wait for a debugger"). `blank` is a `j blank` loop. At `done`, after the images are loaded, mtvec is set back to `trap` (comment: "traps: M emulation, else park"). If there is no valid magic (blank or missing flash) core 0 branches to `blank` as well, and it ends there if the run mask has no bit 0 after SYSCTL has turned a mask of 0 into 0x1 (RUN = 0x1, core 0 still running).

## Consequences

A trap during the boot, a missing image and a run mask without core 0 all leave core 0 in the `blank` loop, which is where a debugger finds it. Code between the first `csrw mtvec, blank` and `done` must not depend on M emulation. `blank` must stay 4-byte aligned (see the alignment ADR).

## Source

fw/boot/boot.S (_start, done, blank, park)

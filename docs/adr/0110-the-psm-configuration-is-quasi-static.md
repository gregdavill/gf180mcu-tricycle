# 0110. The PSM configuration is quasi-static

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The configuration the core reads comes from the registers marked L (locked while CTRL.EN = 1 or STATUS.BUSY = 1).

## Decision

The core treats cfg as quasi-static: it only changes while the state machine is halted, so the core may register derived values (t_m1, t_a, t_b, t_c) and use cfg in long paths without extra timing care.

## Consequences

Any new cfg field must come from an L register. A register that can change while running must not enter cfg.

## Source

Src/psm/psm_pkg.sv (cfg_t), src/psm/psm_regs.sv (cfg decode), src/psm/psm_core.sv (t_* registers)

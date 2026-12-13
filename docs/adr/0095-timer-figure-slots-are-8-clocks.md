# 0095. Timer figure slots are 8 clocks

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

One slot is 8 clocks, so one pass (16 clocks, one tick) is two slots; t0 is a pass start two passes before CTRL_SET takes effect.

## Decision

Sample at tick level with 8-clock slots.

## Consequences

Slot numbers in gen_timer.py assume the 16-clock pass.

## Source

docs/wave/gen_timer.py (T1 sampling)

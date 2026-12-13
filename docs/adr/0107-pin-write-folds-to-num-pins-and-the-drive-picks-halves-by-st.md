# 0107. Pin write folds to NUM_PINS and the drive picks halves by step phase

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

A pin write (SHIFT out pins, MOV pins, SET pins) writes pins (base + i) mod NUM_PINS for i < count with bit i of the value.

## Decision

The value is folded to NUM_PINS bits (later i win when count > NUM_PINS), then rotated by base. pw_v writes the pin values (rise and fall halves), pw_d the pindirs. hold_f sets the rise value to the fall value after the write (EXEC while halted: no step in progress); it only changes the stored value, since outside a running step the drive takes the fall value, so the drive does not wait for it. Drive: in a running step R fills the first half of the step (first, second: R in this cycle's first / second half), otherwise the fall value. A mapped lane owns its pin; outside a running step a lane whose R and F differ shows LANE_IDLE. Open drain: drive low for 0, release for 1, OE following the first half. The lane pin fields are copied into plain signals (lane_en, lane_idle, lane_pin) because icarus does not support variable selects of struct members.

## Consequences

The icarus copy must stay if the testbenches run on icarus. psm_core also loads lane_r_q/lane_f_q with LANE_IDLE during a pin restart because the halted drive already sees idle lanes.

## Source

Src/psm/psm_pin_out.sv (mask/fr/ff, rotl, hold_f, o_r/o_f/o_e, lane loop)

# 0103. Input sampling points: rstream is the last rising edge, frot the falling edge before it

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The io_cell input flops are the first synchroniser stage, i_rise at the rising edge and i_fall at the falling edge before it.

## Decision

Rstream = pins as sampled at the last rising edge (i_rise), used for conditions (WAIT, JMP PIN, restart), MOV and i_rise samples. frot = the pins sampled at the falling edge before it (i_fall), rotated by IN_BASE, for i_fall samples. Each has a second stage unless SYNC_BYP is set for that pin.

## Consequences

The delay line (psm_in_line) assumes this pairing.

## Source

Src/psm/psm_pin_in.sv (rstream, fstream, rrot, frot)

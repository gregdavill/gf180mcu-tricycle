# 0055. Macro halos work around an OpenROAD row-cutting issue

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Halo size around macros while cutting rows works around https://github.com/The-OpenROAD-Project/OpenROAD/issues/8868.

## Decision

FP_MACRO halos 6 um, FP_PDN halos 4 um.

## Consequences

Revisit when OpenROAD fixes the issue.

## Source

librelane/config.yaml (FP_MACRO_HORIZONTAL_HALO, FP_MACRO_VERTICAL_HALO, FP_PDN_HORIZONTAL_HALO, FP_PDN_VERTICAL_HALO)

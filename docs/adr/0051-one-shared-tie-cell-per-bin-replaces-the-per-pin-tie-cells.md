# 0051. One shared tie cell per bin replaces the per-pin tie cells

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The 3.3 V library's only async-reset flop also has a set pin, which is tied high, so floorplanning inserts thousands of one-per-pin tie cells.

## Decision

Tricycle.MergeTieCells runs after OpenROAD.GlobalPlacement and keeps one tie cell per TIE_MERGE_BIN um bin (default 60), driving up to TIE_MERGE_MAX_FANOUT pins (default 10). DESIGN_REPAIR_TIE_FANOUT is False because repair would split them again.

## Consequences

Keep DESIGN_REPAIR_TIE_FANOUT off while the step is in the flow.

## Source

librelane/config.yaml (Tricycle.MergeTieCells substitution, DESIGN_REPAIR_TIE_FANOUT), librelane/plugins/librelane_plugin_tricycle

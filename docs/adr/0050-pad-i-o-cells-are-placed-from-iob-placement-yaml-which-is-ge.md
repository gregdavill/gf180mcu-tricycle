# 0050. Pad I/O cells are placed from iob_placement.yaml, which is generated and valid for slot 1x0p5 only

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Pad I/O cells (src/io/io_cell.sv) must sit next to their pads. The placement file was written by scripts/gen_iob_placement.py from librelane/runs/iobgen/19-openroad-cutrows/chip_top.odb and is not hand-edited.

## Decision

The flow replaces OpenROAD.RepairDesignPostGPL with Odb.ManualGlobalPlacement (MANUAL_GLOBAL_PLACEMENTS from iob_placement.yaml), so design repair buffers the pad nets from where the cells end up. The file is only valid for slot 1x0p5; the Makefile adds it to every run's config list.

## Consequences

Regenerate the file after any change of slot geometry, pad order or io_cell contents. Other slots do not have a matching file.

## Source

librelane/iob_placement.yaml, librelane/config.yaml (meta.substituting_steps), Makefile (LIBRELANE_CONFIGS), scripts/gen_iob_placement.py

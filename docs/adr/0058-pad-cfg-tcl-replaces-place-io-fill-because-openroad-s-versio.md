# 0058. pad_cfg.tcl replaces place_io_fill because OpenROAD's version miscomputes the gaps

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

OpenROAD lln-26.4's place_io_fill gets the gaps between the pads wrong (IO_NORTH: one gap from 381 to 2251 um, across twelve placed pads) and stops with PAD-0001 when its fillers run into the first pad.

## Decision

The local place_io_fill finds the gaps itself from the fixed instances in the row (every fixed non-cover instance overlapping the row; fillers widest first) and fills each gap largest filler first with place_pad, so the fillers get the row's orientation as the pads do. Pad positions are unchanged. It then sources LibreLane's own pad_cfg.tcl. A gap not exactly filled raises PAD 9002; a missing row PAD 9001.

## Consequences

If OpenROAD's place_io_fill is fixed, the replacement can go. The filler widths must be able to tile every gap exactly.

## Source

librelane/pad_cfg.tcl (place_io_fill), librelane/config.yaml (PAD_CFG)

# 0125. Tap cells one site off a tap in the next row are padded so no logic cell abuts them

Status: Accepted (2026-12-13, harden RUN_2026-12-13_14-36-55)

## Context

In gf180mcu_as_sc_mcu7t3v3 every cell's p+ implant runs 0.23 um past the shared VDD rail into the neighbouring row. Logic cells extend it 0.095 um past their left/right edge; fill cells stop 0.08 um inside; tap cells have only n+ at the VDD rail. Row segments that restart after a macro (cut rows, e.g. ROW_366_2) place their taps from their own origin, so 83 tap pairs in adjacent rows end up one site (0.56 um) apart. When a logic cell abuts one tap and a cell abuts the other tap on the far side, the two p+ regions overlap vertically and sit 0.385 um apart diagonally, under PP.2 (0.4 um). RUN_2026-12-13_14-36-55 had one: u_psm0 regs nand2_4 `_3033_` left of TAP_TAPCELL_ROW_366_2_27621 against FILLER_367_2858 right of TAP_TAPCELL_ROW_367_7056 at (2042.4-2042.8, 1881.4-1881.8). Run 11 had none by chance. Detailed placement knows nothing about implants.

## Decision

Two plugin steps (Tricycle.TapGuardPostDPL after OpenROAD.DetailedPlacement, Tricycle.TapGuardPostGRT after OpenROAD.ResizerTimingPostGRT) find every tap that is exactly one site off a tap in the row above or below, set one site of instance padding on each side of those taps (157 taps on this floorplan) and re-legalise; the post-GRT one re-runs global routing. Only fill cells then touch those taps, and fill-to-fill p+ spacing across the offset is 0.56 um. Padding every tap (21,000 abutments) or every cell (DPL_CELL_PADDING) costs far more area and wirelength; padding only the offset taps after the first legalisation moved about 4,000 cells and 2 % HPWL in a test on the RUN_2026-12-13_14-36-55 placement, most of which the later timing steps absorb when it runs early.

## Consequences

The steps print TRI-0001 (taps padded) and TRI-0002 (logic cells still abutting an offset tap; must be 0). Detailed routing's antenna diode insertion legalises without this padding; a diode abutting an offset tap would bring the case back. A floorplan change (macro positions, tap distance, cut rows) changes the set of offset taps but not the rule. Instance padding must stay instance-level: common/dpl_cell_pad.tcl resets master-level padding for CELL_PAD_EXCLUDE masters.

## Source

librelane/plugins/librelane_plugin_tricycle (TapGuardPostDPL, TapGuardPostGRT, tap_guard.tcl, tap_guard_dpl.tcl, tap_guard_grt.tcl); librelane/config.yaml (meta.substituting_steps)

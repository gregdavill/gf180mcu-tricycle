# 0053. Placement and repair margins were tuned against measured violations

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The PSM's decision paths end at pad I/O cells, and one finished at -0.24 ns at max_ss after extraction with the default setup margin. Raising the post-GRT margin to 0.6 ns instead made the post-GRT resizer leave a stale route guide (DRT-0218). OpenROAD's antenna ratio runs a little under KLayout's perimeter-based deck: at 10 percent one macro-input net was left at 401.8 / 400 (ANT.16). Routed parasitics come out about 25-30 percent above the global-route estimate on long nets, and nothing resizes after detailed routing. x2 cells driving 0.15-0.2 pF at 1.2-1.5 ns passed repair but cost the PSM0 pad path 0.26 ns at max_ss.

## Decision

PL_RESIZER_SETUP_SLACK_MARGIN 0.4 ns; GRT_RESIZER_SETUP_SLACK_MARGIN 0.3 (setup repair after global routing too, with margin for routed parasitics above the estimate); hold margins 0.1 both stages; GRT_ANTENNA_REPAIR_MARGIN 20 percent (and DRT 20 percent); MAX_TRANSITION_CONSTRAINT 1.0 ns, below the library's 1.5 ns; DESIGN_REPAIR_MAX_SLEW_PCT and MAX_CAP_PCT 20, the GRT variants 30; wire length limits of 800 um for DESIGN_REPAIR, GRT_DESIGN_REPAIR and CTS_CLK_MAX_WIRE_LENGTH, to buffer long wires whatever their estimated load (debug module to cores) and the clock nets from the pads (clk, TCKC) to their tree roots.

## Consequences

Lowering the margins brings back the post-extraction violations noted above; raising the post-GRT setup margin to 0.6 ns triggers DRT-0218.

## Source

librelane/config.yaml (PL_RESIZER_SETUP_SLACK_MARGIN, GRT_RESIZER_SETUP_SLACK_MARGIN, GRT_ANTENNA_REPAIR_MARGIN, MAX_TRANSITION_CONSTRAINT, DESIGN_REPAIR_*, CTS_CLK_MAX_WIRE_LENGTH)

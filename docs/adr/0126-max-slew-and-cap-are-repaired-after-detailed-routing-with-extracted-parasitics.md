# 0126. Max slew and max capacitance are repaired after detailed routing, with extracted parasitics

Status: Accepted (2026-12-13, tested on RUN_2026-12-13_16-10-35)

## Context

RUN_2026-12-13_16-10-35 met timing at every corner but signed off with 450 max slew and 3 max capacitance violations at max_ss_125C_3v00 (344 on core pins, 106 on pads). The worst core net, u_psm0 u_core `_00900_`, is an oai211_2 driving three pins about 150 um away through 1,445 um of routing (1 mm on Metal4): 0.349 pF against a 0.235 pF limit and a 2.82 ns transition at its far load, past the 1.5 ns end of the liberty tables. LibreLane runs repair_design only in OpenROAD.RepairDesignPostGRT. OpenROAD.ResizerTimingPostGRT and Tricycle.TapGuardPostGRT re-run global routing after it, and those later routes add detours (the `_00900_` detour is already in the step 47 guides) that no repair sees. STA delays past the table edge are extrapolated, and the flow has no signal-integrity analysis, so a weak driver on a long net is the case STA is least able to vouch for.

## Decision

Tricycle.RepairDesignPostDRT runs after OpenROAD.DetailedRouting, at the max-RC corners. Each pass:

1. A child OpenROAD process (drv_detect.tcl) extracts the routed design with the max OpenRCX rules, annotates the max corners and lists every net with a max capacitance violation or a transition above MAX_TRANSITION_CONSTRAINT less TRI_DRV_SLEW_MARGIN_PCT (5 %). The margin covers fill insertion and sign-off extraction: without it three pins at 1.014 ns passed the step and failed sign-off.
2. The step's own process, which never runs RCX, inserts TRI_DRV_BUFFER (buff_8) at the driver of each listed net and moves all loads to the buffer's output. Nets on top-level ports (the pad-side bidir_PAD nets), special, clock-typed, dont-touch nets, and nets already driving only a tri_drv buffer are skipped.
3. global_connect ties the buffer's supply pins; detailed_placement -incremental -use_diamond_legalizer places the buffers with the offset taps padded (ADR 0125); the nets of every new or moved cell lose their wires.
4. global_route -start_incremental/-end_incremental and detailed_route re-route those nets around the existing routing.

The pass repeats (TRI_DRV_PASSES, default 2) until the detector lists nothing it can fix.

## Consequences

On RUN_2026-12-13_16-10-35's routed state, without the margin, one pass took 5 minutes (74 buffers, 74 nets re-routed) and the flow from there signed off with routing DRC, antenna and disconnected pins at 0, max capacitance 3 to 0, max slew 450 to 109 and setup WS at max_ss from +0.44 to +0.83 ns (the old worst path, PSM1 TX to the I/O flop, ran through a repaired net). With the 5 % margin two passes took 8.5 minutes and placed 102 buffers. The 106 left are the 53 pads' PAD pins and ports driving the SDC output load (set_load in chip_top.sdc) past the 1.0 ns MAX_TRANSITION_CONSTRAINT, which no core buffer changes.

Constraints this step works around, each found the hard way in OpenROAD lln-26.4.post5:
- extract_parasitics re-orders wires in the database; detailed_route afterwards stops on DRT-1010 "non-orthogonal wire" (264 on untouched nets). Extraction therefore runs in a separate process on a saved ODB.
- detailed_placement resets every mirrored cell to its row orientation (38,239 cells on this design, MY to R0 and R180 to MX) and the negotiation legaliser moves thousands of cells for 73 buffers. The diamond legaliser moves only the new cells; the step also restores the orientation of any cell that did not move.
- insert_buffer segfaults in dbBlock::makeNewInstName on this flat netlist, so the buffer is built directly in ODB.
- ODB stores instance names with escaped brackets (gen_proc_wrapper\[2\]); STA reports them unescaped. The detector retries the lookup with the instance part escaped.
- io.tcl re-reads the step's env file, so the child is pointed at its ODB through _TRI_DETECT_ODB, not CURRENT_ODB.

The buffers add a cell delay (about 0.2 ns at ss) on the repaired paths; post-route STA is the check. The step's antenna exposure is covered by OpenROAD.CheckAntennas and KLayout.Antenna downstream.

## Source

librelane/plugins/librelane_plugin_tricycle (RepairDesignPostDRT, drv_repair_postdrt.tcl, drv_detect.tcl); librelane/config.yaml (meta.substituting_steps)

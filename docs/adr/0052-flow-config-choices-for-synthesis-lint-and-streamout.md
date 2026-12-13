# 0052. Flow config choices for synthesis, lint and streamout

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Io_cell.sv instantiates standard cells, so the linter needs the PDK models. The PDK config for gf180mcu_as_sc_mcu7t3v3 has no latch techmap, which the MBIST clock gates need (the behavioural ICG in src/mbist/mbist_cells.sv). KLayout writes slightly smaller GDS files than Magic. Output-only pads leave the Y output of gf180mcu_fd_io__bi_24t unused.

## Decision

LINTER_INCLUDE_PDK_MODELS is True. SYNTH_LATCH_MAP points to librelane/latch_map_as_sc_mcu7t3v3.v, which maps $_DLATCH_P_ to gf180mcu_as_sc_mcu7t3v3__dlxtp_2 and $_DLATCH_N_ to dlxtn_2 (ENA from E). PRIMARY_GDSII_STREAMOUT_TOOL is klayout. IGNORE_DISCONNECTED_MODULES lists the io-cell and wafer.space ID/logo macros (gf180mcu_fd_io__bi_24t and ocd variant, gf180mcu_ws_ip__*, gf180mcu_gsd__logo) because of the unused Y output. Area per block: make area runs LibreLane synthesis alone (run tag "area", SYNTH_HIERARCHY_MODE deferred_flatten keeps the hierarchy until a final flatten), then scripts/area.py charges each module of the hierarchical netlist to its block with Liberty cell areas; AREA_OPTS=--per-instance gives one row per instance.

## Consequences

The latch map is needed only for the MBIST/cJTAG gates; removing latches from the RTL removes the need. The area numbers depend on deferred_flatten and on the Liberty tt_025C_3v30 file.

## Source

librelane/config.yaml (LINTER_INCLUDE_PDK_MODELS, SYNTH_LATCH_MAP, PRIMARY_GDSII_STREAMOUT_TOOL, IGNORE_DISCONNECTED_MODULES), librelane/latch_map_as_sc_mcu7t3v3.v, Makefile (area target)

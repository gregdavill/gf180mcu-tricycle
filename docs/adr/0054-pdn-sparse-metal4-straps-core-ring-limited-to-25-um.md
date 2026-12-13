# 0054. PDN: sparse Metal4 straps, core ring limited to 25 um

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Metal4 is wanted for routing. The maximum metal width without slotting is 30 um.

## Decision

Core grid Metal4 (vertical) straps 10 um every 150 um (about 14 percent of Metal4; they were 15 um every 75 um, about 41 percent); Metal5 (horizontal) 15 um every 75 um. The core ring is 25 um wide in both directions, below the 30 um slotting limit. Macros take their power through PDN_MACRO_CONNECTIONS in config instead of RTL power connections (".*u_sram.u_mem.g_mem.u_mem", ".*g_dflt.u_rom", ".*g_mbist.u_mem.u_mem.g_mem.u_mem", ".*u_gram..*.u_mem.u_mem.g_mem.u_mem", all VDD VSS vdd vss).

## Consequences

A macro instance whose hierarchical name does not match one of these patterns gets no power connection.

## Source

librelane/config.yaml (PDN_VWIDTH, PDN_HWIDTH, PDN_VPITCH, PDN_HPITCH, PDN_CORE_RING_*), librelane/pdn/pdn_cfg.tcl

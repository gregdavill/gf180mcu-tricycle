# 0004. The debug module wins the shared SRAM byte port over COREMEM

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

COREMEM (the serial bus byte window into a held core's SRAM) and the debug module both access the cores' SRAM through one byte port.

## Decision

When dbg_cm_req is set the debug module's selects, address and data go to the cores; otherwise COREMEM's. COREMEM waits.

## Consequences

A COREMEM access is delayed while the debugger accesses the SRAM.

## Source

src/chip_core.sv (dbg_cm_req, cm_sel, cm_we, cm_adr, cm_wdat)

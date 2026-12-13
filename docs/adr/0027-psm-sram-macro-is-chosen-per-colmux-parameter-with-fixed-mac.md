# 0027. PSM SRAM macro is chosen per COLMUX parameter, with fixed macro dimensions

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The PSM's IMEM and its two FIFOs are 128x32 SRAM macros, each in an MBIST harness on the IEEE 1500 chain wsi -> wso (instance IDs INST_ID to INST_ID + 2). The macro comes in three column-mux variants with different footprints: COLMUX 4 is R1W8T_Block_128x32, 908.92 x 114.045 um; COLMUX 2 is R1W8T_Block_128x32_m2, 494.44 x 190.905 um; COLMUX 1 is R1W8T_Block_128x32_m1, 293.48 x 324.67 um. SRAM_COLMUX selects the IMEM macro, SRAM_FIFO_COLMUX the FIFO macros (default: equal to SRAM_COLMUX; psm_mem default is 4). The spec's parameter table lists only the m2 and m1 dimensions, so the 4-way (wide, flat) macro size exists only here.

## Decision

The aspect ratio of each PSM's three macros is picked at instantiation time by the COLMUX parameters, so the floorplan can place them on one chip edge next to the PSM pins (spec: IMEM uses m2, FIFOs use m1).

## Consequences

Changing a COLMUX value changes the macro footprint and therefore the floorplan and the macro LEF/GDS set that must be present in the flow. Both parameters must name a variant that exists (1, 2 or 4). The macros config in the flow (librelane/macros) must list the cells of the variants chip_core selects.

## Source

src/psm/psm_mem.sv (parameters SRAM_COLMUX, SRAM_FIFO_COLMUX; psm_sbus .COLMUX, .FIFO_COLMUX); src/chip_core.sv (localparams PSM_SRAM_COLMUX = 2, PSM_FIFO_COLMUX = 1)

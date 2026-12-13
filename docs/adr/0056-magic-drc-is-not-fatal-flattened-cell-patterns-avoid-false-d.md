# 0056. Magic DRC is not fatal; flattened-cell patterns avoid false DRC errors

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Passing Magic DRC is not required for the submission, but it is recommended to fix or review all violations. I/O cells and foundry SRAM cells give false positives unless flattened: contacts (*_CDNS_*), the foundry SRAM cells ("*$$*", M1_N*, M1_P*, M2_M1*, M3_M2*, nmos_5p0*, nmos_1p2*, pmos_5p0*, pmos_1p2*, via1_*, ypass_gate*, G_ring_*), and cells that must be flattened to get rid of 3.3 V devices (DUALGATE drawn into high-level cells: dcap_103*, din_*, mux821_*, rdummy_*, pmoscap_*, xdec_*, ypredec*, xpredec*, prexdec_*, xdec8_*, xdec16_*, xdec32_*, sa_*). The minimum density limit on Metal2 cannot be met.

## Decision

ERROR_ON_MAGIC_DRC False. MAGIC_GDS_FLATGLOB lists the patterns above. KLAYOUT_FILLER_OPTIONS Metal2_ignore_active true ignores active metal on previous and subsequent layers (DM.5_DM.7 and DM.4_DM.6); dummy metal is moved to active metal during the precheck. MAGIC_EXT_UNIQUE notopports because there are several power pads for one power domain. KLayout DRC: one thread per deck, workers max; a high number of workers raises RAM use but can improve performance considerably, and workers * threads should equal the available hardware threads. The "cup" deck is excluded from KLAYOUT_DRC_OPTIONS (see TODO).

## Consequences

New macros with 3.3 V devices drawn as DUALGATE need their cell names added to the flatten list.

## Source

librelane/config.yaml (ERROR_ON_MAGIC_DRC, MAGIC_GDS_FLATGLOB, KLAYOUT_FILLER_OPTIONS, MAGIC_EXT_UNIQUE, KLAYOUT_DRC_THREADS, KLAYOUT_DRC_OPTIONS)

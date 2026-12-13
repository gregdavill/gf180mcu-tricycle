# 0010. Pad ring: foundry I/O and core voltage domains are shorted; ID cells are mandatory

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

In the foundry pads the I/O and core voltage domains are shorted.

## Decision

Power pads are instantiated accordingly. The qrcode_id, shuttle_id, project_id and marker cells are kept (* keep *); they are necessary for tape-out. The wafer.space logo may be removed.

## Consequences

Removing the ID cells blocks tape-out.

## Source

src/chip_top.sv (power pad instances, qrcode_id, shuttle_id, project_id, marker)

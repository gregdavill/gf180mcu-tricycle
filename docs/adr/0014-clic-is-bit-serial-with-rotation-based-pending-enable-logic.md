# 0014. CLIC is bit-serial with rotation-based pending/enable logic

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

32 level-sensitive sources feed one interrupt line per core; a core should take 2 wires, not 31, and avoid wide muxes and a priority encoder.

## Decision

Chip_core sends a snapshot of the sources one bit a clk, source i while the rotation index is i (irq_sof marks index 0). The enable bits are a ring rotating in step with it (ie[0] is source cur); over each rotation two flops accumulate "any pending enabled" and the last such index. At the end of the rotation they become the interrupt line and NEXT. Source 0 is the core's SWI, inserted at index 0. The serial bus port and the 32-bit data buffer are not aligned to the source rotation: the ring is aligned to the rotation, not to the bus beats. The rotation index follows chip_core's; both reset together. A pass covers one whole rotation; NEXT also waits for one to start.

## Consequences

Latency: a source reaches the line within two rotations (64 clks); register accesses take up to two rotations. The line can stay high for one rotation after a source is cleared, so handlers loop on NEXT until it reads 0xFFFF_FFFF: a NEXT read waits for a whole rotation that starts after the request, so it is fresh and leaves the line fresh too. SERV takes the interrupt on a rising edge of line & mstatus.MIE & mie.MTIE; MIE is clear in the handler and set by mret, so a source still pending after mret interrupts again. The rotation index must stay in step with chip_core's.

## Source

src/clic/clic.sv (enable ring, rotation index, NEXT/IP/IE passes)

# 0120. An escape acts at the next TCKC rising edge, which is also the first edge of the new state

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

An escape is TMSC edges while TCKC is high (counted by cjtag_esc). The rising edge that starts the escape is an ordinary bit edge, so the host has already used it for a normal OScan1 slot.

## Decision

The bridge acts on an escape at the next TCKC rising edge. That same edge is the first edge in the new state, so after a selection escape it carries the first activation bit. Deselection is any escape that is neither selection nor reset, so it needs no decode of its own. trst_n is held low from rst_n or a reset escape until the bridge goes online; a deselection escape keeps the TAP state. The esc term in tck_en keeps the edge that acts on an escape from clocking the TAP. On the falling edge, tmsc_oe uses edges_live (esc_live), so an escape in the high phase that ends there keeps TMSC with the host and the bridge does not drive TDO against it. TDO itself is stable at that falling edge because the TAP moved it a whole bit earlier.

## Consequences

Moving the escape decision to a different edge shifts the activation bits by one and breaks the host sequence in the TRM. Removing the esc term in tck_en gives the TAP a spurious clock on every escape. Removing the esc_live term lets the bridge drive TMSC while the host is still sending an escape.

## Source

Src/cjtag/cjtag_bridge.sv (esc, esc_sel, esc_rst, st, trst_n, tck_en, tmsc_oe)

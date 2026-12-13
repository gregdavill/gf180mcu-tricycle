# 0008. cJTAG pads: Schmitt inputs, TMSC input off while driven, TMSC changes at TCKC falling edges

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The two top pads are TCKC and TMSC. TMSC also clocks the escape counters, so both pads are Schmitt.

## Decision

TCKC is an input with a pull-down. TMSC is bidirectional with a pull-up, driven by the bridge in the TDO slot. TMSC's input is off while the bridge drives it, as on the GPIO pads, because the pad's A -> PAD timing arcs only exist with IE low. tmsc_oe switches at TCKC falling edges, so TMSC holds through every TCKC high phase either way.

## Consequences

Enabling the TMSC input while it is driven would break the A -> PAD timing arcs; tmsc_oe must stay aligned to TCKC falling edges.

## Source

src/chip_core.sv (bidir_* for JTAG_PAD and above, jtag_tckc, jtag_tmsc_*)

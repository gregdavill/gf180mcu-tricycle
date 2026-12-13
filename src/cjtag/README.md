# cJTAG bridge

Origin: gf180-cjtag, commit a762d76 (rtl/), copied 2026-10-12; maintained
in this repository since 2026-12-13.
IEEE 1149.7 OScan1 two-pin port (TCKC, TMSC) in front of the JTAG TAP
(src/jtag/jtag_tap.sv). Implementation notes: docs/cjtag.md in the source
repo.

Notes for this chip:
- GF180_CELLS is not defined: the TCK clock gate (latch + AND)
  synthesises from the behavioural model, like the MBIST clock gates.
- ESC_W = 4 (default).

Document references: `docs/cjtag.md` is the source repo's. In this repo
the OScan1 protocol as the chip uses it is in the TRM,
`docs/trm/sections/debug.adoc` ("cJTAG protocol", with "JTAG TAP").

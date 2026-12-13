# Signoff waivers

## Max transition on the pad PAD pins (gf180mcu_ocd_io)

The flow sets a design-wide max_transition of 1.0 ns in the SDC
(MAX_TRANSITION_CONSTRAINT); the I/O cell Liberty itself allows 5.0 ns on
the bidirectional pads' PAD pin. The pad's output transition tables never
go below 1.0 ns: 1.17 ns (fast slew) and 1.57 ns (slow slew) at the
smallest load in the table (3.7 pF, the PAD pin's own capacitance), and
they do not depend on the input slew, so a stronger core driver cannot
help. Every driven pad therefore reports a max slew violation at its PAD
pin and port. A looser `set_max_transition` on the ports does not clear
it: OpenSTA applies the tightest of the design, port and Liberty limits.
The PAD pins drive the package and board, and their edge rate is set by
the pad's slew control, not by the core.

Waived: max_transition violations on `bidir[*].pad/PAD` and the
`bidir_PAD[*]` ports (and the other pad cells' PAD pins). Any max slew
violation elsewhere (core nets, macro pins) is not covered.

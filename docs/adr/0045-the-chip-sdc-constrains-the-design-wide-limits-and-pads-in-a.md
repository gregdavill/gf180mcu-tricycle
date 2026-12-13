# 0045. The chip SDC constrains the design-wide limits and pads in a fixed scheme (no global max capacitance)

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

A design-wide max capacitance (MAX_CAPACITANCE_CONSTRAINT, 0.2 pF) flagged every pad net (the pads' PAD pins are 3.79 pF) and about 360 other nets that the library limits accept. GPIO timing against the input clock is not critical in this application, but bounds on input and output delay are still wanted.

## Decision

No design-wide max capacitance is set; the cell and macro libraries' own per-pin limits apply. The GPIO pads (all bidir pads except the QSPI pads and the two JTAG pads) get min and max input and output delay of IO_DELAY_CONSTRAINT percent of the clock period (a bound only). The GPIO pads go through io_cell (src/io/io_cell.sv): outputs launch from flops next to the pads, inputs are captured there. The DDR halves (output launched on the falling edge, input captured on the falling edge) only make sense against a forwarded or external DDR clock, which only the QSPI pads use, so set_false_path -fall_from clk -to GPIO and -from GPIO -fall_to clk leave them out of the clk I/O budget; their internal half-cycle paths are still timed. The pad input enable follows the registered output enable; its IE -> Y arc only matters while a pin turns around, when nothing samples it (QSPI has dummy cycles between the controller releasing a line and the flash driving it), so set_false_path -through *pad/IE.

## Consequences

Adding a pad type with DDR capture against the core clock needs its own constraints, because the falling-edge halves are false-pathed on all GPIO pads. Re-adding MAX_CAPACITANCE_CONSTRAINT brings back the pad-net false violations.

## Source

librelane/chip_top.sdc (set_max_transition, set_max_fanout, GPIO input/output delay), librelane/config.yaml (MAX_TRANSITION_CONSTRAINT)

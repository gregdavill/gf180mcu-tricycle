# Pad I/O cells

`io_cell.sv`: registers between the core and each bidir pad (output,
output enable, input), DDR capable (XOR ODDR, rise/fall input capture),
built from library cells so they can be placed next to their pads
(`librelane/iob_placement.yaml`, `scripts/gen_iob_placement.py`).
Test: `make test-iob`.

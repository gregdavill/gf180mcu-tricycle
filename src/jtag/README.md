# JTAG TAP

`jtag_tap.sv` came from gf180-sram-mbist (commit c3ccfe1, see
`src/mbist/README.md`) and is maintained here: it carries the chip's own
instructions (RISC-V debug transport) next to the MBIST ones.

The TAP sits behind a cJTAG bridge (`src/cjtag`, IEEE 1149.7 OScan1): two
pads, TCKC (bidir 48) and TMSC (bidir 49), instead of TCK/TMS/TDI/TDO. The
bridge holds the TAP in reset (`trst_n`) from the chip reset until a host
activates it, and after a reset escape. Hosts: OpenOCD with an FTDI
adapter in `oscan1_mode` (`openocd/tricycle.cfg`); in simulation,
`CJtag` in `cocotb/jtag.py`.

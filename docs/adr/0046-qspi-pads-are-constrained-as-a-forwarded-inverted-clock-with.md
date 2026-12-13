# 0046. QSPI pads are constrained as a forwarded inverted clock with a per-PSM generated clock

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

SPI devices sit on PSM pins 0-5 (ALT mode): CS, SCK, IO0-IO3. They are bidir pad 2 (flash, PSM1, fw/psm/flash.s) and bidir pad 30 (PSRAM, PSM0, fw/psm/psram.s). The programs drive SCK through the io_cell ODDR with clk inverted, and data from the clk rising edge. Device timing assumed (flash W25Q-class, PSRAM APS6404-class at 3.3 V): data/CS setup to SCK rising 2.0 ns (flash tDVCH, PSRAM tSP); data/CS hold after SCK rising 2.0 ns (tCHDX, tHD); output valid after SCK falling 6.0 ns (tCLQV, tACLK); output hold after SCK falling 1.5 ns (tCLQX, tKOH).

## Decision

The constraints are for the fastest setting, SCK = clk forwarded through the io_cell ODDR (a divided SCK only has more margin). SCK at the pad is a generated clock (create_generated_clock from clk_pad/Y, -invert, divide 1): it falls with the clk rising edge that launches the data and rises half a cycle later, where the device samples. Its latency is propagated through the io_cell flops and the pad, so the output checks see the skew between SCK and the other pads. Outputs: set_output_delay against SCK max = setup, min = -hold. Data changes with the clk rising edge (the falling-edge ODDR half repeats it), so falling-edge launches are false-pathed. CS asserts at least one cycle before the first SCK rising edge (the PSM programs), hence a setup multicycle of 2 and hold multicycle of 1 to CS. Releasing a line (output enable off) leaves it at its last level until the device drives it, so the hold check through *pad/OE is false-pathed for the data lines and CS; CS is always driven in ALT mode. The SCK pad's own input (GPIO mode only) would time the clock as data, so it is false-pathed. Inputs: launched by SCK falling (input delay max tv, min tho, -clock_fall). Read sample point: qspi_rx_half is the number of half clk cycles from the SCK falling edge that launches a beat to the io_cell capture (the PSM's SHIFTCTRL.IN_DLY + 1; even: the rising-edge capture flop, odd: the falling-edge one). The data window (tv to T + tho after SCK falls, plus the round trip) must contain it. IN_DLY is programmable (software calibrates it), so the SDC default is the middle of the window at the slow corner: pad round trip (SCK out, data in) about 13.1 ns max and 11.0 ns min post-route, less 2 ns clock insertion at the capture flop. Result: 50 MHz gives 2 (IN_DLY 1), 100 MHz gives 4 (IN_DLY 3). Even values use a setup multicycle of half/2 to the rising capture and false-path the falling one; odd values use (half+1)/2 to the falling capture and false-path the rising one.

## Consequences

Qspi_rt_max/min are post-route measurements and must be re-measured when the pad round trip changes. Moving a PSM to other pads, or changing the PSM programs' clocking, needs qspi_bases updated. The PSM pad numbers (2 and 30) are shared with PSM0_PAD/PSM1_PAD in src/chip_core.sv.

## Source

librelane/chip_top.sdc (qspi_bases, qspi_pad_ids, qspi_tsu/th/tv/tho, qspi_rt_max/min, qspi_rx_half, create_generated_clock qspi*_sck, set_multicycle_path, set_false_path), src/chip_core.sv (PSM0_PAD, PSM1_PAD), fw/psm/flash.s, fw/psm/psram.s

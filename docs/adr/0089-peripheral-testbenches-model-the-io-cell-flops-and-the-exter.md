# 0089. Peripheral testbenches model the io_cell flops and the external devices at fixed timings

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Psm_tb and extmem_tb model the io_cell registers behaviourally on each pin: o_rise drives the pad in the high phase after the rising edge that samples it, o_fall in the low phase; i_rise samples the pad at the rising edge, i_fall at the falling edge before it. External models: SPI slave sends 0xA5 MSB first (mode 0: first bit at CS# low, the next after each SCK falling edge), RDY on pin 4; W25Q128JV-class flash, single wire, mode 0, READ 0x03, output data changes `TCO ns after SCK falls (6 ns, override with -DTCO=n); APS6404L-class PSRAM in SPI mode, 0xEB quad read with 6 wait clocks and 0x38 quad write, mode 0, output data changes 5.5 ns after SCK falls in extmem_tb and 7 ns in psm_tb (APS6404-class); CS# is pulled up in the pad (chip_core INIT_PU). gpio_tb models the io_cell input flop (u_i_rise, a plain D flop) so that the input path starts at the pad. spi_tb has the I/O cell flops (one clk out for SCK, MOSI and CS#, one clk in for MISO, no pad delays) and a slave with an 8 ns clock-to-output delay. i2c_tb has OE flops at the pads (one clk), input flops (one clk), open-drain bus, ideal pull-ups. rst_tb has clk falling at 1 ns so the asynchronous resets see a negedge, pads idle high (pull-ups), TCKC (pad 52) low, NUM_BIDIR_PADS = 54.

## Decision

Model the registers and device delays as listed so the figures show the real pad-to-core path latencies.

## Consequences

A change to io_cell register timing or to the pad count must be reflected in these models and the figures regenerated.

## Source

docs/wave/psm_tb.sv, docs/wave/extmem_tb.sv, docs/wave/gpio_tb.sv, docs/wave/spi_tb.sv, docs/wave/i2c_tb.sv, docs/wave/rst_tb.sv

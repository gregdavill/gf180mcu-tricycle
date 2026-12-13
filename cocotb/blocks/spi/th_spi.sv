// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_spi (
  input  wire  clk,
  input  wire  rst_n,
  input  wire  sbus_tx_vld,
  input  wire  sbus_tx,
  output logic sbus_rx_vld,
  output logic sbus_rx,
  output wire  spi_sclk,
  output wire  spi_mosi,
  output wire  spi_cs,
  input  wire  spi_miso,
  output logic irq,
  output logic busy
);

  logic sck, mosi, cs_n, miso_q;
  logic sck_q, mosi_q, cs_q;

  spi u_dut (
    .clk_i (clk),
    .rst_n (rst_n),
    .rx_vld(sbus_tx_vld),
    .rx    (sbus_tx),
    .tx_vld(sbus_rx_vld),
    .tx    (sbus_rx),
    .sck   (sck),
    .mosi  (mosi),
    .cs_n  (cs_n),
    .miso  (miso_q),
    .irq   (irq),
    .busy  (busy)
  );

  always_ff @(posedge clk) begin
    sck_q  <= sck;
    mosi_q <= mosi;
    cs_q   <= cs_n;
  end

  wire #6 pad_sck = sck_q;
  wire #6 pad_mosi = mosi_q;
  wire #6 pad_cs = cs_q;
  wire #3 pad_miso = spi_miso;

  assign spi_sclk = pad_sck;
  assign spi_mosi = pad_mosi;
  assign spi_cs   = pad_cs;

  always_ff @(posedge clk) begin
    miso_q <= pad_miso;
  end

endmodule

`default_nettype wire

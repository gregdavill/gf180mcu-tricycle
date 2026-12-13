// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_uart (
  input  wire  clk,
  input  wire  rst_n,
  input  wire  sbus_tx_vld,
  input  wire  sbus_tx,
  output logic sbus_rx_vld,
  output logic sbus_rx,
  input  wire  sbus_dbg,
  output logic txd,
  input  wire  rxd,
  output logic irq_rx,
  output logic irq_tx,
  output logic rxv,
  output logic txe
);

  uart u_dut (
    .clk_i (clk),
    .rst_n (rst_n),
    .rx_vld(sbus_tx_vld),
    .rx    (sbus_tx),
    .tx_vld(sbus_rx_vld),
    .tx    (sbus_rx),
    .dbg   (sbus_dbg),
    .txd   (txd),
    .rxd   (rxd),
    .irq_rx(irq_rx),
    .irq_tx(irq_tx),
    .rxv   (rxv),
    .txe   (txe)
  );

endmodule

`default_nettype wire

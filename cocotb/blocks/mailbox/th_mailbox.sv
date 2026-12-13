// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_mailbox (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        sbus_tx_vld,
  input  wire        sbus_tx,
  output logic       sbus_rx_vld,
  output logic       sbus_rx,
  input  wire        sbus_dbg,
  output logic [2:0] irq
);

  mailbox #(
    .NUM_CORES(3)
  ) u_dut (
    .clk_i (clk),
    .rst_n (rst_n),
    .rx_vld(sbus_tx_vld),
    .rx    (sbus_tx),
    .tx_vld(sbus_rx_vld),
    .tx    (sbus_rx),
    .dbg   (sbus_dbg),
    .irq_o (irq)
  );

endmodule

`default_nettype wire

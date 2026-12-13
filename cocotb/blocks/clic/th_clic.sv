// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_clic (
  input  wire  clk,
  input  wire  rst_n,
  input  wire  sbus_tx_vld,
  input  wire  sbus_tx,
  output logic sbus_rx_vld,
  output logic sbus_rx,
  input  wire  irq_ser,
  input  wire  irq_sof,
  output logic irq_o
);

  clic u_dut (
    .clk_i  (clk),
    .rst_n  (rst_n),
    .rx_vld (sbus_tx_vld),
    .rx     (sbus_tx),
    .tx_vld (sbus_rx_vld),
    .tx     (sbus_rx),
    .irq_ser(irq_ser),
    .irq_sof(irq_sof),
    .irq_o  (irq_o)
  );

endmodule

`default_nettype wire

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_timer (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        sbus_tx_vld,
  input  wire        sbus_tx,
  output logic       sbus_rx_vld,
  output logic       sbus_rx,
  output logic [7:0] timer_out,
  input  wire  [7:0] timer_in,
  output logic [3:0] irq,
  output logic       irq_time
);

  timer #(
    .W  (16),
    .CH (4),
    .NIN(8)
  ) u_dut (
    .clk_i    (clk),
    .rst_n    (rst_n),
    .rx_vld   (sbus_tx_vld),
    .rx       (sbus_tx),
    .tx_vld   (sbus_rx_vld),
    .tx       (sbus_rx),
    .timer_out(timer_out),
    .timer_in (timer_in),
    .irq_o    (irq),
    .irq_time (irq_time)
  );

endmodule

`default_nettype wire

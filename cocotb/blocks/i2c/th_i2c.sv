// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_i2c (
  input  wire  clk,
  input  wire  rst_n,
  input  wire  sbus_tx_vld,
  input  wire  sbus_tx,
  output logic sbus_rx_vld,
  output logic sbus_rx,
  output wire  i2c_scl,
  output wire  i2c_sda,
  input  wire  dev_scl,
  input  wire  dev_sda,
  input  wire  rogue_scl,
  input  wire  rogue_sda,
  output logic scl_oe,
  output logic sda_oe,
  output logic irq,
  output logic busy
);

  logic scl_oe_w, sda_oe_w;
  logic scl_oe_q, sda_oe_q;
  logic scl_in, sda_in;

  i2c u_dut (
    .clk_i (clk),
    .rst_n (rst_n),
    .rx_vld(sbus_tx_vld),
    .rx    (sbus_tx),
    .tx_vld(sbus_rx_vld),
    .tx    (sbus_rx),
    .scl_oe(scl_oe_w),
    .sda_oe(sda_oe_w),
    .scl_i (scl_in),
    .sda_i (sda_in),
    .irq   (irq),
    .busy  (busy)
  );

  always_ff @(posedge clk) begin
    scl_oe_q <= scl_oe_w;
    sda_oe_q <= sda_oe_w;
  end

  wire #(150, 5) scl_bus = !scl_oe_q && dev_scl && rogue_scl;
  wire #(150, 5) sda_bus = !sda_oe_q && dev_sda && rogue_sda;

  always_ff @(posedge clk) begin
    scl_in <= scl_bus;
    sda_in <= sda_bus;
  end

  assign i2c_scl = scl_bus;
  assign i2c_sda = sda_bus;
  assign scl_oe  = scl_oe_q;
  assign sda_oe  = sda_oe_q;

endmodule

`default_nettype wire

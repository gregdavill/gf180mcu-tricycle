// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_io_cell #(
  parameter bit DDR_OUT = 1'b1,
  parameter bit DDR_IN  = 1'b1
) (
  input  wire  clk,
  input  wire  rst_n,
  input  wire  o_rise,
  input  wire  o_fall,
  input  wire  oe,
  output logic i_rise,
  output logic i_fall,
  output logic pad_a,
  output logic pad_oe,
  input  wire  pad_y
);

  io_cell #(
    .DDR_OUT(DDR_OUT),
    .DDR_IN (DDR_IN)
  ) u_dut (
    .clk   (clk),
    .rst_n (rst_n),
    .o_rise(o_rise),
    .o_fall(o_fall),
    .oe    (oe),
    .i_rise(i_rise),
    .i_fall(i_fall),
    .pad_a (pad_a),
    .pad_oe(pad_oe),
    .pad_y (pad_y)
  );

endmodule

`default_nettype wire

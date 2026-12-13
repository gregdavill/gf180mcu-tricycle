// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module R1W8T_Block_16x32 (
  input  wire [ 3:0] a1,
  input  wire [31:0] d1,
  input  wire [ 3:0] we1,
  input  wire        ce1,
  input  wire        clk1,
  output wire [31:0] q1,
  input  wire [ 3:0] a2,
  input  wire        ce2,
  input  wire        clk2,
  output wire [31:0] q2
);

  mbist_sram_core #(
    .DEPTH(16),
    .WIDTH(32)
  ) u_core (
    .clk1(clk1),
    .ce1 (ce1),
    .a1  (a1),
    .d1  (d1),
    .we1 (we1),
    .q1  (q1),
    .clk2(clk2),
    .ce2 (ce2),
    .a2  (a2),
    .q2  (q2)
  );

endmodule

`default_nettype wire

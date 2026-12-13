// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module ROM_2048x8 #(
  parameter string MEMFILE = ""
) (
  input  wire [10:0] a,
  input  wire        ce,
  input  wire        clk,
  output wire [ 7:0] q
);

  mbist_rom_core #(
    .DEPTH(2048),
    .WIDTH(8)
  ) u_core (
    .clk(clk),
    .ce (ce),
    .a  (a),
    .q  (q)
  );

endmodule

`default_nettype wire

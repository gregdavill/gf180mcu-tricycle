// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module ROM_64x32 #(
  parameter string MEMFILE = ""
) (
  input  wire [ 5:0] a,
  input  wire        ce,
  input  wire        clk,
  output wire [31:0] q
);

  mbist_rom_core #(
    .DEPTH(64),
    .WIDTH(32)
  ) u_core (
    .clk(clk),
    .ce (ce),
    .a  (a),
    .q  (q)
  );

endmodule

`default_nettype wire

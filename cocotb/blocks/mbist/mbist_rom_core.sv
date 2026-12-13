// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module mbist_rom_core #(
  parameter  int unsigned DEPTH = 64,
  parameter  int unsigned WIDTH = 32,
  localparam int unsigned AW    = $clog2(DEPTH)
) (
  input  wire             clk,
  input  wire             ce,
  input  wire [   AW-1:0] a,
  output reg  [WIDTH-1:0] q
);

  wire [127:0] flt = th_mbist.flt;

  wire rf_en = flt[0];
  wire [10:0] rf_addr = flt[11:1];
  wire [31:0] rf_xor = flt[43:12];

  reg [WIDTH-1:0] mem[DEPTH];

  function automatic [31:0] hash32(input logic [31:0] x);
    reg [31:0] h;
    begin
      h      = (x + 32'd1) * 32'h9E3779B1;
      h      = h ^ (h >> 15);
      h      = h * 32'h85EBCA6B;
      h      = h ^ (h >> 13);
      hash32 = h;
    end
  endfunction

  initial begin
    for (int i = 0; i < DEPTH; i++) begin
      mem[i] = WIDTH'(hash32(32'(i)));
    end
  end

  always @(posedge clk) begin
    if (ce) begin
      q <= mem[a] ^ ((rf_en && a == rf_addr[AW-1:0]) ? WIDTH'(rf_xor) : '0);
    end
  end

endmodule

`default_nettype wire

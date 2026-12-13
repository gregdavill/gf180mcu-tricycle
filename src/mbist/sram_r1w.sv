// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module sram_r1w #(
  parameter  int unsigned DEPTH  = 16,
  parameter  int unsigned WIDTH  = 8,
  parameter  int unsigned COLMUX = 4,
  localparam int unsigned AW     = $clog2(DEPTH),
  localparam int unsigned WE_W   = (WIDTH + 7) / 8
) (
  input  logic             clk1,
  input  logic             ce1,
  input  logic [   AW-1:0] a1,
  input  logic [WIDTH-1:0] d1,
  input  logic [ WE_W-1:0] we1,
  output logic [WIDTH-1:0] q1,

  input  logic             clk2,
  input  logic             ce2,
  input  logic [   AW-1:0] a2,
  output logic [WIDTH-1:0] q2
);

`ifdef FPGA
  logic [WIDTH-1:0] mem[DEPTH];
  logic [AW-1:0] a1_l;

  always_ff @(posedge clk1) begin
    if (ce1) begin
      for (int i = 0; i < WIDTH; i++) begin
        if (we1[i/8]) begin
          mem[a1][i] <= d1[i];
        end
      end
      a1_l <= a1;
    end
  end
  assign q1 = mem[a1_l];

  always_ff @(posedge clk2) begin
    if (ce2) begin
      q2 <= mem[a2];
    end
  end
`else
  `define R1W_MACRO(name) \
      name u_mem (.a1(a1), .d1(d1), .we1(we1), .ce1(ce1), .clk1(clk1), .q1(q1), \
                  .a2(a2), .ce2(ce2), .clk2(clk2), .q2(q2));

  if (DEPTH == 16 && WIDTH == 8) begin : g_mem
    `R1W_MACRO(R1W8T_Block_16x8)
  end else if (DEPTH == 16 && WIDTH == 32) begin : g_mem
    `R1W_MACRO(R1W8T_Block_16x32)
  end else if (DEPTH == 64 && WIDTH == 8) begin : g_mem
    `R1W_MACRO(R1W8T_Block_64x8)
  end else if (DEPTH == 128 && WIDTH == 8) begin : g_mem
    `R1W_MACRO(R1W8T_Block_128x8)
  end else if (DEPTH == 128 && WIDTH == 32 && COLMUX == 2) begin : g_mem
    `R1W_MACRO(R1W8T_Block_128x32_m2)
  end else if (DEPTH == 128 && WIDTH == 32 && COLMUX == 1) begin : g_mem
    `R1W_MACRO(R1W8T_Block_128x32_m1)
  end else if (DEPTH == 128 && WIDTH == 32) begin : g_mem
    `R1W_MACRO(R1W8T_Block_128x32)
  end else if (DEPTH == 512 && WIDTH == 8) begin : g_mem
    `R1W_MACRO(R1W8T_Block_512x8)
  end else if (DEPTH == 512 && WIDTH == 32) begin : g_mem
    `R1W_MACRO(R1W8T_Block_512x32)
  end else begin : g_mem
    `R1W_MACRO(R1W8T_Block_unsupported_size)
  end

  `undef R1W_MACRO
`endif

endmodule

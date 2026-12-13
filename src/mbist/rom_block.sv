// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module rom_block #(
  parameter  int unsigned              DEPTH     = 64,
  parameter  int unsigned              WIDTH     = 32,
  parameter  logic        [8*1024-1:0] INIT_FILE = "",
  localparam int unsigned              AW        = $clog2(DEPTH)
) (
  input  logic             clk,
  input  logic             ce,
  input  logic [   AW-1:0] a,
  output logic [WIDTH-1:0] q
);

`ifdef FPGA
  logic [WIDTH-1:0] mem[DEPTH];
  initial begin
    $readmemh(INIT_FILE, mem);
  end

  always_ff @(posedge clk) begin
    if (ce) begin
      q <= mem[a];
    end
  end
`else

  `define ROM_MACRO(name) \
      if (INIT_FILE != "") begin : g_file \
        name #(.MEMFILE(INIT_FILE)) u_rom (.a(a), .ce(ce), .clk(clk), .q(q)); \
      end else begin : g_dflt \
        name u_rom (.a(a), .ce(ce), .clk(clk), .q(q)); \
      end

  if (DEPTH == 64 && WIDTH == 32) begin : g_mem
    `ROM_MACRO(ROM_64x32)
  end else if (DEPTH == 512 && WIDTH == 8) begin : g_mem
    `ROM_MACRO(ROM_512x8)
  end else if (DEPTH == 2048 && WIDTH == 8) begin : g_mem
    `ROM_MACRO(ROM_2048x8)
  end else begin : g_mem
    `ROM_MACRO(ROM_unsupported_size)
  end

  `undef ROM_MACRO
`endif

endmodule

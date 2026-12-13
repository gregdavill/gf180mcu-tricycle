// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module cjtag_esc #(
  parameter  int unsigned ESC_W = 4,
  localparam int unsigned CNT_W = ESC_W + 1
) (
  input  logic             rst_n,
  input  logic             tckc,
  input  logic             tmsc,
  output logic [CNT_W-1:0] edges,
  output logic [CNT_W-1:0] edges_live
);

  function automatic logic [ESC_W-1:0] g2b(input logic [ESC_W-1:0] g);
    for (int i = 0; i < ESC_W; i++) begin
      g2b[i] = ^(g >> i);
    end
  endfunction

  function automatic logic [ESC_W-1:0] b2g(input logic [ESC_W-1:0] b);
    b2g = b ^ (b >> 1);
  endfunction

  function automatic logic [CNT_W-1:0] span(
      input logic [ESC_W-1:0] r_to, input logic [ESC_W-1:0] r_from, input logic [ESC_W-1:0] f_to,
      input logic [ESC_W-1:0] f_from);
    span = {1'b0, ESC_W'(g2b(r_to) - g2b(r_from))} + {1'b0, ESC_W'(g2b(f_to) - g2b(f_from))};
  endfunction

  logic [ESC_W-1:0] gr, gf;

  always_ff @(posedge tmsc or negedge rst_n) begin
    if (!rst_n) begin
      gr <= '0;
    end else begin
      gr <= b2g(g2b(gr) + 1'b1);
    end
  end

  always_ff @(negedge tmsc or negedge rst_n) begin
    if (!rst_n) begin
      gf <= '0;
    end else begin
      gf <= b2g(g2b(gf) + 1'b1);
    end
  end

  logic [ESC_W-1:0] r0, f0;
  logic [ESC_W-1:0] r1, f1;

  always_ff @(posedge tckc or negedge rst_n) begin
    if (!rst_n) begin
      r0 <= '0;
      f0 <= '0;
    end else begin
      r0 <= gr;
      f0 <= gf;
    end
  end

  always_ff @(negedge tckc or negedge rst_n) begin
    if (!rst_n) begin
      r1 <= '0;
      f1 <= '0;
    end else begin
      r1 <= gr;
      f1 <= gf;
    end
  end

  assign edges      = span(r1, r0, f1, f0);
  assign edges_live = span(gr, r0, gf, f0);

endmodule

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module mbist_sram_core #(
  parameter  int unsigned DEPTH = 16,
  parameter  int unsigned WIDTH = 8,
  localparam int unsigned AW    = $clog2(DEPTH),
  localparam int unsigned WE_W  = (WIDTH + 7) / 8
) (
  input  wire             clk1,
  input  wire             ce1,
  input  wire [   AW-1:0] a1,
  input  wire [WIDTH-1:0] d1,
  input  wire [ WE_W-1:0] we1,
  output wire [WIDTH-1:0] q1,
  input  wire             clk2,
  input  wire             ce2,
  input  wire [   AW-1:0] a2,
  output wire [WIDTH-1:0] q2
);

  wire [127:0] flt = th_mbist.flt;

  wire sa_en = flt[0];
  wire sa_val = flt[1];
  wire [1:0] sa_port = flt[3:2];
  wire [7:0] sa_addr = flt[11:4];
  wire [5:0] sa_bit = flt[17:12];
  wire tf_en = flt[18];
  wire tf_dir = flt[19];
  wire [7:0] tf_addr = flt[27:20];
  wire [5:0] tf_bit = flt[33:28];
  wire cf_en = flt[34];
  wire cf_trig = flt[35];
  wire cf_inv = flt[36];
  wire cf_val = flt[37];
  wire [7:0] ag_addr = flt[45:38];
  wire [5:0] ag_bit = flt[51:46];
  wire [7:0] vi_addr = flt[59:52];
  wire [5:0] vi_bit = flt[65:60];
  wire af_en = flt[66];
  wire [7:0] af_a = flt[74:67];
  wire [7:0] af_b = flt[82:75];

  reg [WIDTH-1:0] mem[DEPTH];
  reg [WIDTH-1:0] q1_r, q2_r;
  reg [AW-1:0] a2_latch;
  reg ce2_latch;

  initial begin
    for (int i = 0; i < DEPTH; i++) begin
      mem[i] = '0;
    end
    q1_r = '0;
    q2_r = '0;
  end

  function automatic [AW-1:0] alias_a(input logic [AW-1:0] a);
    alias_a = (af_en && a == af_a[AW-1:0]) ? af_b[AW-1:0] : a;
  endfunction

  function automatic [WIDTH-1:0] rd(input logic [AW-1:0] a, input int port);
    reg [AW-1:0] ae;
    reg [WIDTH-1:0] v;
    begin
      ae = alias_a(a);
      v  = mem[ae];
      if (sa_en && sa_port[port] && ae == sa_addr[AW-1:0]) begin
        v[sa_bit] = sa_val;
      end
      rd = v;
    end
  endfunction

  reg [AW-1:0] ae;
  reg [WIDTH-1:0] old_w, new_w;

  always @(posedge clk1) begin
    if (ce1) begin
      ae = alias_a(a1);
      if (|we1) begin
        old_w = mem[ae];
        new_w = old_w;
        for (int i = 0; i < WIDTH; i++) begin
          if (we1[i/8]) begin
            new_w[i] = d1[i];
          end
        end
        if (tf_en && ae == tf_addr[AW-1:0]) begin
          if (!tf_dir ? (!old_w[tf_bit] && new_w[tf_bit]) : (old_w[tf_bit] && !new_w[tf_bit])) begin
            new_w[tf_bit] = old_w[tf_bit];
          end
        end
        mem[ae] = new_w;
        if (cf_en && ae == ag_addr[AW-1:0]) begin
          if (!cf_trig ?
              (!old_w[ag_bit] && new_w[ag_bit]) : (old_w[ag_bit] && !new_w[ag_bit])) begin
            mem[vi_addr[AW-1:0]][vi_bit] = cf_inv ? !mem[vi_addr[AW-1:0]][vi_bit] : cf_val;
          end
        end
      end
      q1_r <= rd(a1, 0);
    end
  end

  assign q1 = q1_r;

  always @(posedge clk2) begin
    ce2_latch <= ce2;
    if (ce2) begin
      a2_latch <= a2;
    end
  end

  always @(negedge clk2) begin
    if (ce2_latch) begin
      q2_r <= rd(a2_latch, 1);
    end
  end

  assign q2 = q2_r;

endmodule

`default_nettype wire

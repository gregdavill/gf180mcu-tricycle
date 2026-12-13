// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_ram #(
  parameter  int unsigned DEPTH   = 128,
  parameter  bit          MACRO   = 1'b1,
  parameter  bit          MBIST   = 1'b0,
  parameter  int unsigned INST_ID = 0,
  parameter  int unsigned COLMUX  = 4,
  localparam int unsigned AW      = $clog2(DEPTH)
) (
  input  logic          clk,
  input  logic          we1,
  input  logic [AW-1:0] a1,
  input  logic [  31:0] d1,
  input  logic [AW-1:0] a2,
  output logic [  31:0] q2,

  input  logic wrck,
  input  logic wrstn,
  input  logic select_wir,
  input  logic capture_wr,
  input  logic shift_wr,
  input  logic update_wr,
  input  logic wsi,
  output logic wso,
  output logic mbist_mode
);

  if (MACRO && MBIST) begin : g_mbist
    mbist_r1w_wrap #(
      .DEPTH     (DEPTH),
      .WIDTH     (32),
      .ROW_LSB   ($clog2(COLMUX)),
      .INST_ID   (INST_ID),
      .COLMUX    (COLMUX),
      .P2_CLK_MUX(1'b0)
    ) u_mem (
      .wrck      (wrck),
      .wrstn     (wrstn),
      .select_wir(select_wir),
      .capture_wr(capture_wr),
      .shift_wr  (shift_wr),
      .update_wr (update_wr),
      .wsi       (wsi),
      .wso       (wso),
      .clk       (clk),
      .f_ce1     (we1),
      .f_a1      (a1),
      .f_d1      (d1),
      .f_we1     ({4{we1}}),
      .f_q1      (),
      .f_clk2    (clk),
      .f_rst2_n  (1'b1),
      .f_ce2     (1'b1),
      .f_a2      (a2),
      .f_q2      (q2),
      .mbist_mode(mbist_mode)
    );
  end else begin : g_nombist
    assign wso        = wsi;
    assign mbist_mode = 1'b0;
    logic _unused_1500;
    assign _unused_1500 = ^{wrck, wrstn, select_wir, capture_wr, shift_wr, update_wr};
  end

  if (MACRO && !MBIST) begin : g_macro
`ifdef FPGA
    logic [31:0] mem[DEPTH];
    always_ff @(posedge clk) begin
      if (we1) begin
        mem[a1] <= d1;
      end
      q2 <= mem[a2];
    end
`else
    logic [31:0] q1_unused;
    if (DEPTH == 128 && COLMUX == 2) begin : g_128
      R1W8T_Block_128x32_m2 u_mem (
        .a1  (a1),
        .d1  (d1),
        .we1 ({4{we1}}),
        .ce1 (we1),
        .clk1(clk),
        .q1  (q1_unused),
        .a2  (a2),
        .ce2 (1'b1),
        .clk2(clk),
        .q2  (q2)
      );
    end else if (DEPTH == 128 && COLMUX == 1) begin : g_128
      R1W8T_Block_128x32_m1 u_mem (
        .a1  (a1),
        .d1  (d1),
        .we1 ({4{we1}}),
        .ce1 (we1),
        .clk1(clk),
        .q1  (q1_unused),
        .a2  (a2),
        .ce2 (1'b1),
        .clk2(clk),
        .q2  (q2)
      );
    end else if (DEPTH == 128) begin : g_128
      R1W8T_Block_128x32 u_mem (
        .a1  (a1),
        .d1  (d1),
        .we1 ({4{we1}}),
        .ce1 (we1),
        .clk1(clk),
        .q1  (q1_unused),
        .a2  (a2),
        .ce2 (1'b1),
        .clk2(clk),
        .q2  (q2)
      );
    end else if (DEPTH == 64) begin : g_64
      R1W8T_Block_64x32 u_mem (
        .a1  (a1),
        .d1  (d1),
        .we1 ({4{we1}}),
        .ce1 (we1),
        .clk1(clk),
        .q1  (q1_unused),
        .a2  (a2),
        .ce2 (1'b1),
        .clk2(clk),
        .q2  (q2)
      );
    end else if (DEPTH == 32) begin : g_32
      R1W8T_Block_32x32 u_mem (
        .a1  (a1),
        .d1  (d1),
        .we1 ({4{we1}}),
        .ce1 (we1),
        .clk1(clk),
        .q1  (q1_unused),
        .a2  (a2),
        .ce2 (1'b1),
        .clk2(clk),
        .q2  (q2)
      );
    end else if (DEPTH == 16) begin : g_16
      R1W8T_Block_16x32 u_mem (
        .a1  (a1),
        .d1  (d1),
        .we1 ({4{we1}}),
        .ce1 (we1),
        .clk1(clk),
        .q1  (q1_unused),
        .a2  (a2),
        .ce2 (1'b1),
        .clk2(clk),
        .q2  (q2)
      );
    end else if (DEPTH == 8) begin : g_8
      R1W8T_Block_8x32 u_mem (
        .a1  (a1),
        .d1  (d1),
        .we1 ({4{we1}}),
        .ce1 (we1),
        .clk1(clk),
        .q1  (q1_unused),
        .a2  (a2),
        .ce2 (1'b1),
        .clk2(clk),
        .q2  (q2)
      );
    end else begin : g_bad_depth
      $error("psm_ram: no R1W8T macro of this depth");
    end
`endif
  end else if (!MACRO) begin : g_flops
    logic [31:0] mem[DEPTH];
    logic [AW-1:0] a2_q;
    always_ff @(posedge clk) begin
      if (we1) begin
        mem[a1] <= d1;
      end
      a2_q <= a2;
    end
    assign q2 = mem[a2_q];
  end

endmodule

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_r1w_wrap #(
  parameter  int unsigned DEPTH   = 16,
  parameter  int unsigned WIDTH   = 8,
  parameter  int unsigned ROW_LSB = 2,
  parameter  int unsigned INST_ID    = 0,
  parameter  int unsigned COLMUX     = 4,
  parameter  bit          P2_CLK_MUX = 1'b1,
  localparam int unsigned AW      = $clog2(DEPTH),
  localparam int unsigned WE_W    = (WIDTH + 7) / 8
) (
  input  logic             wrck,
  input  logic             wrstn,
  input  logic             select_wir,
  input  logic             capture_wr,
  input  logic             shift_wr,
  input  logic             update_wr,
  input  logic             wsi,
  output logic             wso,

  input  logic             clk,
  input  logic             f_ce1,
  input  logic [AW-1:0]    f_a1,
  input  logic [WIDTH-1:0] f_d1,
  input  logic [WE_W-1:0]  f_we1,
  output logic [WIDTH-1:0] f_q1,

  input  logic             f_clk2,
  input  logic             f_rst2_n,
  input  logic             f_ce2,
  input  logic [AW-1:0]    f_a2,
  output logic [WIDTH-1:0] f_q2,

  output logic             mbist_mode
);

  logic             s_ce1, s_clk2, s_ce2;
  logic [AW-1:0]    s_a1, s_a2;
  logic [WIDTH-1:0] s_d1, s_q1, s_q2;
  logic [WE_W-1:0]  s_we1;

  mbist_r1w #(
    .DEPTH   (DEPTH),
    .WIDTH   (WIDTH),
    .ROW_LSB (ROW_LSB),
    .INST_ID    (INST_ID),
    .P2_CLK_MUX (P2_CLK_MUX)
  ) u_mbist (
    .wrck       (wrck),
    .wrstn      (wrstn),
    .select_wir (select_wir),
    .capture_wr (capture_wr),
    .shift_wr   (shift_wr),
    .update_wr  (update_wr),
    .wsi        (wsi),
    .wso        (wso),
    .clk        (clk),
    .f_ce1      (f_ce1),
    .f_a1       (f_a1),
    .f_d1       (f_d1),
    .f_we1      (f_we1),
    .f_q1       (f_q1),
    .f_clk2     (f_clk2),
    .f_rst2_n   (f_rst2_n),
    .f_ce2      (f_ce2),
    .f_a2       (f_a2),
    .f_q2       (f_q2),
    .mbist_mode (mbist_mode),
    .s_ce1      (s_ce1),
    .s_a1       (s_a1),
    .s_d1       (s_d1),
    .s_we1      (s_we1),
    .s_q1       (s_q1),
    .s_clk2     (s_clk2),
    .s_ce2      (s_ce2),
    .s_a2       (s_a2),
    .s_q2       (s_q2)
  );

  sram_r1w #(.DEPTH(DEPTH), .WIDTH(WIDTH), .COLMUX(COLMUX)) u_mem (
    .clk1 (clk),    .ce1 (s_ce1), .a1 (s_a1), .d1 (s_d1), .we1 (s_we1), .q1 (s_q1),
    .clk2 (s_clk2), .ce2 (s_ce2), .a2 (s_a2), .q2 (s_q2)
  );

endmodule

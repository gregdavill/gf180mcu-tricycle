// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_rom_wrap #(
  parameter  int unsigned              DEPTH     = 64,
  parameter  int unsigned              WIDTH     = 32,
  parameter  int unsigned              INST_ID   = 0,
  parameter  logic        [8*1024-1:0] INIT_FILE = "",
  parameter  int unsigned              SIG_W     = 32,
  parameter  logic        [ SIG_W-1:0] SIG_POLY  = 32'h04C1_1DB7,
  parameter  logic        [ SIG_W-1:0] SIG_SEED  = '1,
  parameter  logic        [ SIG_W-1:0] EXP_SIG   = '0,
  parameter  bit                       EXP_LOAD  = 1'b0,
  parameter  bit                       CLK_GATE  = 1'b0,
  localparam int unsigned              AW        = $clog2(DEPTH)
) (
  input  logic wrck,
  input  logic wrstn,
  input  logic select_wir,
  input  logic capture_wr,
  input  logic shift_wr,
  input  logic update_wr,
  input  logic wsi,
  output logic wso,

  input  logic             clk,
  input  logic             f_ce,
  input  logic [   AW-1:0] f_a,
  output logic [WIDTH-1:0] f_q,

  output logic mbist_mode
);

  logic m_clk, m_ce;
  logic [   AW-1:0] m_a;
  logic [WIDTH-1:0] m_q;

  mbist_rom #(
    .DEPTH   (DEPTH),
    .WIDTH   (WIDTH),
    .INST_ID (INST_ID),
    .SIG_W   (SIG_W),
    .SIG_POLY(SIG_POLY),
    .SIG_SEED(SIG_SEED),
    .EXP_SIG (EXP_SIG),
    .EXP_LOAD(EXP_LOAD),
    .CLK_GATE(CLK_GATE)
  ) u_bist (
    .wrck      (wrck),
    .wrstn     (wrstn),
    .select_wir(select_wir),
    .capture_wr(capture_wr),
    .shift_wr  (shift_wr),
    .update_wr (update_wr),
    .wsi       (wsi),
    .wso       (wso),
    .clk       (clk),
    .f_ce      (f_ce),
    .f_a       (f_a),
    .f_q       (f_q),
    .mbist_mode(mbist_mode),
    .m_clk     (m_clk),
    .m_ce      (m_ce),
    .m_a       (m_a),
    .m_q       (m_q)
  );

  rom_block #(
    .DEPTH    (DEPTH),
    .WIDTH    (WIDTH),
    .INIT_FILE(INIT_FILE)
  ) u_rom (
    .clk(m_clk),
    .ce (m_ce),
    .a  (m_a),
    .q  (m_q)
  );

endmodule

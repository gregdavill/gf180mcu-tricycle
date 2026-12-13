// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_mbist #(
  parameter int unsigned        KIND    = 0,
  parameter int unsigned        DEPTH   = 16,
  parameter int unsigned        WIDTH   = 8,
  parameter int unsigned        ROW_LSB = 2,
  parameter int unsigned        INST_ID = 5,
  parameter logic        [31:0] EXP_SIG = 32'd0
) (
  input  wire          clk,
  input  wire          wrck,
  input  wire          wrstn,
  input  wire          select_wir,
  input  wire          capture_wr,
  input  wire          shift_wr,
  input  wire          update_wr,
  input  wire          wsi,
  output logic         wso,
  input  wire          f_ce1,
  input  wire  [ 10:0] f_a1,
  input  wire  [ 31:0] f_d1,
  input  wire  [  3:0] f_we1,
  output logic [ 31:0] f_q1,
  input  wire          f_ce2,
  input  wire  [  6:0] f_a2,
  output logic [ 31:0] f_q2,
  output logic         mbist_mode,
  input  wire  [127:0] flt,
  output logic         eng_start,
  output logic         eng_busy,
  output logic         eng_done
);

  localparam int unsigned AW = $clog2(DEPTH);

  if (KIND == 0) begin : g_sram
    logic [WIDTH-1:0] q1, q2;

    mbist_r1w_wrap #(
      .DEPTH     (DEPTH),
      .WIDTH     (WIDTH),
      .ROW_LSB   (ROW_LSB),
      .INST_ID   (INST_ID),
      .P2_CLK_MUX(1'b0)
    ) u_dut (
      .wrck      (wrck),
      .wrstn     (wrstn),
      .select_wir(select_wir),
      .capture_wr(capture_wr),
      .shift_wr  (shift_wr),
      .update_wr (update_wr),
      .wsi       (wsi),
      .wso       (wso),
      .clk       (clk),
      .f_ce1     (f_ce1),
      .f_a1      (f_a1[AW-1:0]),
      .f_d1      (f_d1[WIDTH-1:0]),
      .f_we1     (f_we1[(WIDTH+7)/8-1:0]),
      .f_q1      (q1),
      .f_clk2    (clk),
      .f_rst2_n  (wrstn),
      .f_ce2     (f_ce2),
      .f_a2      (f_a2[AW-1:0]),
      .f_q2      (q2),
      .mbist_mode(mbist_mode)
    );

    assign f_q1      = 32'(q1);
    assign f_q2      = 32'(q2);
    assign eng_start = u_dut.u_mbist.start;
    assign eng_busy  = u_dut.u_mbist.busy;
    assign eng_done  = u_dut.u_mbist.done;

  end else begin : g_rom
    logic [WIDTH-1:0] q;

    mbist_rom_wrap #(
      .DEPTH   (DEPTH),
      .WIDTH   (WIDTH),
      .INST_ID (INST_ID),
      .EXP_SIG (EXP_SIG),
      .EXP_LOAD(1'b0),
      .CLK_GATE(1'b0)
    ) u_dut (
      .wrck      (wrck),
      .wrstn     (wrstn),
      .select_wir(select_wir),
      .capture_wr(capture_wr),
      .shift_wr  (shift_wr),
      .update_wr (update_wr),
      .wsi       (wsi),
      .wso       (wso),
      .clk       (clk),
      .f_ce      (f_ce1),
      .f_a       (f_a1[AW-1:0]),
      .f_q       (q),
      .mbist_mode(mbist_mode)
    );

    assign f_q1      = 32'(q);
    assign f_q2      = 32'd0;
    assign eng_start = u_dut.u_bist.start;
    assign eng_busy  = u_dut.u_bist.busy;
    assign eng_done  = u_dut.u_bist.done;

  end

endmodule

`default_nettype wire

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_fifo #(
  parameter  int unsigned DEPTH   = 128,
  parameter  bit          MACRO   = 1'b1,
  parameter  bit          MBIST   = 1'b0,
  parameter  int unsigned INST_ID = 0,
  parameter  int unsigned COLMUX  = 4,
  localparam int unsigned AW      = $clog2(DEPTH),
  localparam int unsigned CW      = AW + 1
) (
  input logic clk,
  input logic rst_n,
  input logic flush,

  input  logic          push,
  input  logic [  31:0] wdata,
  output logic [CW-1:0] used,
  output logic [CW-1:0] used_next,

  input  logic          pop,
  output logic [CW-1:0] avail,
  output logic          empty0,
  output logic          empty1,
  output logic [  31:0] head,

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

  logic [CW-1:0] wptr, wlag, rptr, rnext;

  assign rnext     = rptr + CW'(pop);
  assign used      = wptr - rptr;
  assign used_next = flush ? '0 : (wptr + CW'(push)) - rnext;
  assign avail     = wlag - rptr;
  assign empty0    = flush || wptr == rptr;
  assign empty1    = flush || wptr - rptr == CW'(1);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wptr <= '0;
      wlag <= '0;
      rptr <= '0;
    end else if (flush) begin
      wptr <= '0;
      wlag <= '0;
      rptr <= '0;
    end else begin
      wptr <= wptr + CW'(push);
      wlag <= wptr;
      rptr <= rnext;
    end
  end

  psm_ram #(
    .DEPTH  (DEPTH),
    .MACRO  (MACRO),
    .MBIST  (MBIST),
    .INST_ID(INST_ID),
    .COLMUX (COLMUX)
  ) u_ram (
    .clk       (clk),
    .we1       (push && !flush),
    .a1        (wptr[AW-1:0]),
    .d1        (wdata),
    .a2        (flush ? '0 : rnext[AW-1:0]),
    .q2        (head),
    .wrck      (wrck),
    .wrstn     (wrstn),
    .select_wir(select_wir),
    .capture_wr(capture_wr),
    .shift_wr  (shift_wr),
    .update_wr (update_wr),
    .wsi       (wsi),
    .wso       (wso),
    .mbist_mode(mbist_mode)
  );

endmodule

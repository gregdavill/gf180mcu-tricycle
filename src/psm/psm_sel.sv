// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_sel #(
  parameter  int unsigned NUM_PINS   = 16,
  parameter  int unsigned IMEM_DEPTH = 128,
  parameter  int unsigned XY_WIDTH   = 16,
  localparam int unsigned NP         = NUM_PINS,
  localparam int unsigned PCW        = $clog2(IMEM_DEPTH),
  localparam int unsigned XW         = XY_WIDTH
) (
  input  logic           clk,
  input  logic           rst_n,
  input  logic           decide_next,
  input  logic           xmode_next,
  input  logic           restart,

  input  logic           prst,
  input  logic           busy,
  input  logic           begin_ok,
  input  logic           pr_push,

  input  logic [PCW-1:0] e_pc,     pc_q,
  input  logic [XW-1:0]  e_x,      x_q,
  input  logic [XW-1:0]  e_y,      y_q,
  input  logic [5:0]     e_ocnt,   ocnt_q,
  input  logic [3:0]     e_lane_r, lane_r_q,
  input  logic [3:0]     e_lane_f, lane_f_q,
  input  logic [3:0]     lane_idle,
  input  logic [1:0]     e_mode,
  input  logic           e_first, e_second,
  input  logic           c_first, c_second,
  input  logic           e_tx_pop, e_mov_pc, e_pw_v, e_pw_d,
  input  logic           e_rxw_v, e_rxw_pp,
  input  logic [NP-1:0]  pin_r_q, pin_f_q,

  input  logic           r_rxw_v, r_rxw_pp, r_flush,
  input  logic           rxw_in,
  input  logic [5:0]     u_lt,
  input  logic           rx_pop,
  input  logic           rx_flush,
  input  logic [2:0]     rx_depth_lt,

  input  logic           tx_empty0, tx_empty1,

  output logic [PCW-1:0] f_pc,
  output logic [XW-1:0]  f_x, f_y,
  output logic [5:0]     f_ocnt,
  output logic           f_txe,
  output logic [2:0]     f_rx_lt,
  output logic           f_mov_pc,
  output logic           f_soft_rst,

  output logic [NP-1:0]  p_pin_r,
  output logic           p_pw_v, p_pw_d,
  output logic           p_run, p_first, p_second,
  output logic [3:0]     p_lane_r, p_lane_f
);

  // -- Decide pipeline --------------------------------------------------------
  logic sa_q, sb_q;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sa_q <= 1'b0;
      sb_q <= 1'b0;
    end else begin
      sa_q <= decide_next;
      sb_q <= decide_next || xmode_next;
    end
  end

  // -- Stage decode -----------------------------------------------------------
  logic inst, cdn, nxt, rst_now, term, push;
  logic [2:0] ix;
  assign inst    = sb_q && (!sa_q || (!prst && !busy && begin_ok));
  assign cdn     = sa_q && !prst && busy;
  assign nxt     = sa_q && !prst && !busy;
  assign rst_now = sa_q && prst;

  assign f_soft_rst = restart || rst_now;
  assign f_pc       = inst ? e_pc : pc_q;
  assign f_x        = inst ? e_x : x_q;
  assign f_y        = inst ? e_y : y_q;
  assign f_ocnt     = f_soft_rst ? 6'd32 : inst ? e_ocnt : ocnt_q;
  assign f_mov_pc   = inst && e_mov_pc;
  assign f_txe      = (inst && e_tx_pop) ? tx_empty1 : tx_empty0;

  // -- RX level lookahead -----------------------------------------------------
  assign term = inst    ? (e_rxw_v && !e_rxw_pp)
              : rst_now ? (pr_push || (r_rxw_v && !r_rxw_pp))
              : sa_q    ? (r_rxw_v && !r_rxw_pp)
              :           1'b0;
  assign push = rxw_in || (sa_q && r_flush);
  assign ix   = 3'd1 + 3'(push) + 3'(term) - 3'(rx_pop);
  always_comb
    for (int k = 0; k < 3; k++)
      f_rx_lt[k] = rx_flush ? rx_depth_lt[k] : u_lt[ix + 3'(k)];

  // -- Pin and lane selection -------------------------------------------------
  assign p_pin_r  = nxt ? pin_f_q : pin_r_q;
  assign p_pw_v   = inst && e_pw_v;
  assign p_pw_d   = inst && e_pw_d;
  assign p_run    = inst ? (e_mode == psm_pkg::M_RUN) : cdn;
  assign p_first  = inst ? e_first  : cdn ? c_first  : 1'b1;
  assign p_second = inst ? e_second : cdn ? c_second : 1'b1;
  assign p_lane_r = inst ? e_lane_r : rst_now ? lane_idle : lane_r_q;
  assign p_lane_f = inst ? e_lane_f : rst_now ? lane_idle : lane_f_q;

endmodule

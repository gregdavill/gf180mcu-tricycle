// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_in_line #(
  parameter  int unsigned XY_WIDTH = 16,
  localparam int unsigned XW       = XY_WIDTH
) (
  input  logic          clk,
  input  logic          rst_n,
  /* verilator lint_off UNUSEDSIGNAL */
  input  psm_pkg::cfg_t cfg,
  /* verilator lint_on UNUSEDSIGNAL */

  input  logic          decide,
  input  logic          clear,
  input  logic          xmode_next,

  input  logic          start,
  input  logic          start_in,
  input  logic          in_ddr,
  input  logic [1:0]    in_aux,
  input  logic [1:0]    in_w,
  input  logic          run,
  input  logic          countdown,
  input  logic          first,
  input  logic          second,
  input  logic          last,
  input  logic [XW-1:0] x,

  input  logic [5:0]    icnt,

  output logic          f_v,
  output logic [1:0]    f_aux,
  output logic [1:0]    f_w,
  output logic          r_v,
  output logic [1:0]    r_aux,
  output logic [1:0]    r_w,
  output logic [XW-1:0] s_x,
  output logic          ap0,
  output logic          ap1,
  output logic [5:0]    cnt0,
  output logic [5:0]    cnt1,
  output logic          pending
);

  // -- State registers --------------------------------------------------------
  logic               sreq_v_q, sreq_ddr_q, sreq_ins1_q;
  logic [1:0]         sreq_aux_q, sreq_w_q;
  logic [3:0]         lf_v_q, lr_v_q;
  logic               f_vx_q, r_vx_q;
  logic [3:0][1:0]    lf_aux_q, lf_w_q, lr_aux_q, lr_w_q;
  logic [3:0][XW-1:0] lx_q;
  logic [13:0]        ctl_q;

  logic               n_sreq_v, n_sreq_ddr, n_sreq_ins1;
  logic [1:0]         n_sreq_aux, n_sreq_w;
  logic [3:0]         n_lf_v, n_lr_v;
  logic [3:0][1:0]    n_lf_aux, n_lf_w, n_lr_aux, n_lr_w;
  logic [3:0][XW-1:0] n_lx;
  logic               ins1, ins2, smp_fall;
  logic [2:0]         sdel;
  logic [1:0]         si;

  // -- Sample scheduling ------------------------------------------------------
  always_comb begin
    n_sreq_v    = sreq_v_q;
    n_sreq_ddr  = sreq_ddr_q;
    n_sreq_ins1 = sreq_ins1_q;
    n_sreq_aux  = sreq_aux_q;
    n_sreq_w    = sreq_w_q;
    n_lf_v      = lf_v_q;
    n_lr_v      = lr_v_q;
    n_lf_aux    = lf_aux_q;
    n_lf_w      = lf_w_q;
    n_lr_aux    = lr_aux_q;
    n_lr_w      = lr_w_q;
    n_lx        = lx_q;
    ins1 = 1'b0; ins2 = 1'b0; smp_fall = 1'b0; sdel = '0; si = '0;

    if (decide) begin
      for (int i = 0; i < 3; i++) begin
        n_lf_v[i]   = lf_v_q[i+1];
        n_lr_v[i]   = lr_v_q[i+1];
        n_lf_aux[i] = lf_aux_q[i+1];
        n_lf_w[i]   = lf_w_q[i+1];
        n_lr_aux[i] = lr_aux_q[i+1];
        n_lr_w[i]   = lr_w_q[i+1];
        n_lx[i]     = lx_q[i+1];
      end
      n_lf_v[3] = 1'b0;
      n_lr_v[3] = 1'b0;
    end

    if (start) begin
      n_sreq_v    = start_in;
      n_sreq_ins1 = 1'b0;
      if (start_in) begin
        n_sreq_ddr = in_ddr;
        n_sreq_aux = in_aux;
        n_sreq_w   = in_w;
      end
    end

    if (run && n_sreq_v) begin
      if (!second && !n_sreq_ins1) begin
        ins1        = 1'b1;
        n_sreq_ins1 = 1'b1;
      end
      if (last) begin
        ins2     = n_sreq_ddr;
        n_sreq_v = 1'b0;
      end
    end
    for (int k = 0; k < 2; k++) begin
      if (k == 0 ? ins1 : ins2) begin
        sdel     = (k == 0) ? 3'd1 + 3'((3'(first) + 3'(cfg.in_dly) + 3'd1) >> 1)
                            : 3'd2 + 3'((3'(cfg.in_dly) + 3'd1) >> 1);
        smp_fall = (k == 0) ? first ^ cfg.in_dly[0] : cfg.in_dly[0];
        si       = 2'(sdel - 3'd1);
        if (smp_fall) begin
          n_lf_v[si]   = 1'b1;
          n_lf_aux[si] = n_sreq_aux;
          n_lf_w[si]   = n_sreq_w;
        end else begin
          n_lr_v[si]   = 1'b1;
          n_lr_aux[si] = n_sreq_aux;
          n_lr_w[si]   = n_sreq_w;
        end
        if (n_sreq_aux == psm_pkg::AUX_X) n_lx[si] = x;
      end
    end
  end

  // -- Counter control --------------------------------------------------------
  logic       ins_r0;
  logic [5:0] ic_dec, w_f1, w_r1, w_f0, w_r0;
  logic [1:0] nr_w1;
  logic [13:0] ctl_dec, ctl_hold, ctl_clr_dec, ctl_clr_hold;
  assign ins_r0 = countdown && sreq_v_q && !sreq_ins1_q && !first && !second &&
                  cfg.in_dly == 2'd0;
  assign nr_w1  = ins_r0 ? sreq_w_q : lr_w_q[1];
  assign w_f1   = psm_pkg::width(lf_w_q[1], cfg.wide);
  assign w_r1   = psm_pkg::width(nr_w1, cfg.wide);
  assign w_f0   = psm_pkg::width(lf_w_q[0], cfg.wide);
  assign w_r0   = psm_pkg::width(lr_w_q[0], cfg.wide);
  assign ic_dec = (lf_v_q[0] || lr_v_q[0]) ? cnt1 : icnt;
  assign ctl_dec      = psm_pkg::smp_ctrl(ic_dec, lf_v_q[1], w_f1, lr_v_q[1] || ins_r0, w_r1,
                                          cfg.autopush, cfg.push_thr);
  assign ctl_hold     = psm_pkg::smp_ctrl(icnt, lf_v_q[0], w_f0, lr_v_q[0], w_r0,
                                          cfg.autopush, cfg.push_thr);
  assign ctl_clr_dec  = psm_pkg::smp_ctrl(ic_dec, 1'b0, 6'd0, 1'b0, 6'd0, cfg.autopush, cfg.push_thr);
  assign ctl_clr_hold = psm_pkg::smp_ctrl(icnt, 1'b0, 6'd0, 1'b0, 6'd0, cfg.autopush, cfg.push_thr);

  // -- Register update --------------------------------------------------------
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sreq_v_q    <= 1'b0;
      sreq_ddr_q  <= 1'b0;
      sreq_ins1_q <= 1'b0;
      sreq_aux_q  <= '0;
      sreq_w_q    <= '0;
      lf_v_q      <= '0;
      lr_v_q      <= '0;
      f_vx_q      <= 1'b0;
      r_vx_q      <= 1'b0;
      ctl_q       <= '0;
    end else begin
      sreq_v_q    <= clear ? 1'b0 : n_sreq_v;
      sreq_ddr_q  <= n_sreq_ddr;
      sreq_ins1_q <= n_sreq_ins1;
      sreq_aux_q  <= n_sreq_aux;
      sreq_w_q    <= n_sreq_w;
      lf_v_q      <= clear ? '0 : n_lf_v;
      lr_v_q      <= clear ? '0 : n_lr_v;
      f_vx_q      <= !clear && !xmode_next && n_lf_v[0];
      r_vx_q      <= !clear && !xmode_next && n_lr_v[0];
      ctl_q       <= clear ? (decide ? ctl_clr_dec : ctl_clr_hold)
                           : (decide ? ctl_dec : ctl_hold);
    end
  end

  always_ff @(posedge clk) begin
    lf_aux_q <= n_lf_aux;
    lf_w_q   <= n_lf_w;
    lr_aux_q <= n_lr_aux;
    lr_w_q   <= n_lr_w;
    lx_q     <= n_lx;
  end

  assign f_v     = f_vx_q;
  assign f_aux   = lf_aux_q[0];
  assign f_w     = lf_w_q[0];
  assign r_v     = r_vx_q;
  assign r_aux   = lr_aux_q[0];
  assign r_w     = lr_w_q[0];
  assign s_x     = lx_q[0];
  assign {ap0, ap1, cnt0, cnt1} = ctl_q;
  assign pending = (|lf_v_q[3:1]) || (|lr_v_q[3:1]);

endmodule

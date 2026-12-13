// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_pin_out #(
  parameter  int unsigned NUM_PINS = 16,
  localparam int unsigned NP       = NUM_PINS,
  localparam int unsigned PB       = $clog2(NP)
) (
  /* verilator lint_off UNUSEDSIGNAL */
  input  psm_pkg::cfg_t          cfg,
  /* verilator lint_on UNUSEDSIGNAL */
  input  logic          [NP-1:0] pin_r,
  input  logic          [NP-1:0] pin_f,
  input  logic          [NP-1:0] pindir,
  input  logic                   pw_v,
  input  logic                   pw_d,
  input  logic          [PB-1:0] pw_base,
  input  logic          [   5:0] pw_cnt,
  input  logic          [  31:0] pw_r,
  input  logic          [  31:0] pw_f,
  input  logic                   hold_f,
  input  logic                   run,
  input  logic                   first,
  input  logic                   second,
  input  logic          [   3:0] lane_r,
  input  logic          [   3:0] lane_f,
  output logic          [NP-1:0] n_pin_r,
  output logic          [NP-1:0] n_pin_f,
  output logic          [NP-1:0] n_pindir,
  output logic          [NP-1:0] pin_o_rise,
  output logic          [NP-1:0] pin_o_fall,
  output logic          [NP-1:0] pin_oe
);

  // -- Rotation ---------------------------------------------------------------
  function automatic logic [NP-1:0] rotl(input logic [NP-1:0] x, input logic [PB-1:0] n);
    /* verilator lint_off UNUSEDSIGNAL */
    logic [2*NP-1:0] dd;
    /* verilator lint_on UNUSEDSIGNAL */
    dd   = {x, x} << n;
    rotl = dd[2*NP-1:NP];
  endfunction

  // -- Pin writes -------------------------------------------------------------
  logic [NP-1:0] mask, fr, ff, wm, wr, wf, w_pin_r;
  always_comb begin
    for (int j = 0; j < NP; j++) begin
      mask[j] = 6'(j) < pw_cnt;
      fr[j]   = pw_r[j];
      ff[j]   = pw_f[j];
      for (int k = 1; k < 32 / NP; k++) begin
        if (6'(j + NP * k) < pw_cnt) begin
          fr[j] = pw_r[j+NP*k];
          ff[j] = pw_f[j+NP*k];
        end
      end
    end
    wm       = rotl(mask, pw_base);
    wr       = rotl(fr, pw_base);
    wf       = rotl(ff, pw_base);
    w_pin_r  = pw_v ? ((pin_r & ~wm) | (wr & wm)) : pin_r;
    n_pin_f  = pw_v ? ((pin_f & ~wm) | (wf & wm)) : pin_f;
    n_pindir = pw_d ? ((pindir & ~wm) | (wr & wm)) : pindir;
    n_pin_r  = hold_f ? n_pin_f : w_pin_r;
  end

  // -- Output lanes -----------------------------------------------------------
  logic [NP-1:0] o_r, o_f, o_e;
  logic lr, lf;
  logic [4:0] lpin;
  logic [3:0] lane_en, lane_idle;
  logic [19:0] lane_pin;
  logic [NP-1:0] od;
  assign lane_en   = cfg.lane_en;
  assign lane_idle = cfg.lane_idle;
  assign lane_pin  = cfg.lane_pin;
  assign od        = cfg.od[NP-1:0];

  always_comb begin
    o_r  = (run && first) ? w_pin_r : n_pin_f;
    o_f  = (run && second) ? w_pin_r : n_pin_f;
    o_e  = n_pindir;
    lr   = 1'b0;
    lf   = 1'b0;
    lpin = '0;
    for (int l = 0; l < 4; l++) begin
      lpin = 5'(lane_pin >> (5 * l));
      if (lane_en[l] && 32'(lpin) < NP) begin
        if (run) begin
          lr = first ? lane_r[l] : lane_f[l];
          lf = second ? lane_r[l] : lane_f[l];
        end else if (lane_r[l] != lane_f[l]) begin
          lr = lane_idle[l];
          lf = lane_idle[l];
        end else begin
          lr = lane_r[l];
          lf = lane_r[l];
        end
        o_r[lpin[PB-1:0]] = lr;
        o_f[lpin[PB-1:0]] = lf;
        o_e[lpin[PB-1:0]] = 1'b1;
      end
    end
    pin_oe     = (o_e & ~od) | (~o_r & od);
    pin_o_rise = o_r & ~od;
    pin_o_fall = o_f & ~od;
  end

endmodule

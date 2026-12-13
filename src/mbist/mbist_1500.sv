// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_1500 #(
  parameter  int unsigned              DEPTH    = 16,
  parameter  int unsigned              WIDTH    = 8,
  parameter  int unsigned              INST_ID  = 0,
  localparam int unsigned              AW       = $clog2(DEPTH),
  parameter  int unsigned              CTRL_W   = mbist_pkg::CTRL_W,
  parameter  logic        [CTRL_W-1:0] CTRL_RST = '0,
  parameter  int unsigned              STAT_W   = mbist_pkg::STAT_FIXED + AW + WIDTH,
  parameter  int unsigned              EXP_W    = 0,
  parameter  bit                       EXP_LOAD = 1'b0,
  localparam int unsigned              EXPW1    = (EXP_W > 0) ? EXP_W : 1,
  parameter  logic        [ EXPW1-1:0] EXP_RST  = '0,
  localparam int unsigned              INFO_W   = mbist_pkg::INFO_W,
  localparam int unsigned              SR_W1    = (STAT_W > INFO_W) ? STAT_W : INFO_W,
  localparam int unsigned              SR_W2    = (CTRL_W > EXP_W) ? CTRL_W : EXP_W,
  localparam int unsigned              SR_W     = (SR_W1 > SR_W2) ? SR_W1 : SR_W2
) (
  input  logic wrck,
  input  logic wrstn,
  input  logic select_wir,
  input  logic capture_wr,
  input  logic shift_wr,
  input  logic update_wr,
  input  logic wsi,
  output logic wso,

  output logic [CTRL_W-1:0] ctrl,
  output logic              start_tgl,

  input  logic              busy,
  input  logic              ready,
  input  logic [STAT_W-1:0] status,
  output logic [ EXPW1-1:0] exp
);

  localparam logic [INFO_W-1:0] INFO = {INST_ID[7:0], AW[3:0], WIDTH[7:0]};

  // -- Wrapper registers ------------------------------------------------------
  logic [mbist_pkg::WIR_W-1:0] wir_sr, wir;
  logic wby;
  logic [SR_W-1:0] sr, sr_nx;

  logic sel_ctrl, sel_stat, sel_info, sel_exp, sel_byp;

  always_comb begin
    sel_ctrl = !select_wir && (wir == mbist_pkg::MB_CTRL);
    sel_stat = !select_wir && (wir == mbist_pkg::MB_STATUS);
    sel_info = !select_wir && (wir == mbist_pkg::MB_INFO);
    sel_exp  = !select_wir && (EXP_W > 0) && (wir == mbist_pkg::MB_EXP);
    sel_byp  = !select_wir && !(sel_ctrl || sel_stat || sel_info || sel_exp);

    sr_nx    = {1'b0, sr[SR_W-1:1]};
    if (sel_ctrl) begin
      sr_nx[CTRL_W-1] = wsi;
    end
    if (sel_stat) begin
      sr_nx[STAT_W-1] = wsi;
    end
    if (sel_info) begin
      sr_nx[INFO_W-1] = wsi;
    end
    if (sel_exp) begin
      sr_nx[EXPW1-1] = wsi;
    end
  end

  // -- Shift and capture ------------------------------------------------------
  always_ff @(posedge wrck or negedge wrstn) begin
    if (!wrstn) begin
      wir_sr <= '0;
      wby    <= 1'b0;
      sr     <= '0;
    end else begin
      if (select_wir) begin
        if (capture_wr) begin
          wir_sr <= {ready, 2'b01};
        end else if (shift_wr) begin
          wir_sr <= {wsi, wir_sr[mbist_pkg::WIR_W-1:1]};
        end
      end

      if (sel_byp) begin
        if (capture_wr) begin
          wby <= 1'b0;
        end else if (shift_wr) begin
          wby <= wsi;
        end
      end

      if (!select_wir && !sel_byp) begin
        if (capture_wr) begin
          if (sel_ctrl) begin
            sr[CTRL_W-1:0]            <= ctrl;
            sr[mbist_pkg::CTRL_START] <= busy;
          end
          if (sel_stat) begin
            sr[STAT_W-1:0] <= status;
          end
          if (sel_info) begin
            sr[INFO_W-1:0] <= INFO;
          end
          if (sel_exp) begin
            sr[EXPW1-1:0] <= exp;
          end
        end else if (shift_wr) begin
          sr <= sr_nx;
        end
      end
    end
  end

  // -- Update registers -------------------------------------------------------
  always_ff @(negedge wrck or negedge wrstn) begin
    if (!wrstn) begin
      wir       <= mbist_pkg::WS_BYPASS;
      ctrl      <= CTRL_RST;
      start_tgl <= 1'b0;
    end else if (update_wr) begin
      if (select_wir) begin
        wir <= wir_sr;
      end
      if (sel_ctrl) begin
        ctrl                        <= sr[CTRL_W-1:0];
        ctrl[mbist_pkg::CTRL_START] <= 1'b0;
        if (sr[mbist_pkg::CTRL_START]) begin
          start_tgl <= ~start_tgl;
        end
      end
    end
  end

  // -- Expected signature -----------------------------------------------------
  if (EXP_W > 0 && EXP_LOAD) begin : g_exp
    always_ff @(negedge wrck or negedge wrstn) begin
      if (!wrstn) begin
        exp <= EXP_RST;
      end else if (update_wr && sel_exp) begin
        exp <= sr[EXPW1-1:0];
      end
    end
  end else begin : g_exp_const
    assign exp = EXP_RST;
  end

  // -- Wrapper serial output --------------------------------------------------
  always_comb begin
    if (select_wir) begin
      wso = wir_sr[0];
    end else if (sel_byp) begin
      wso = wby;
    end else begin
      wso = sr[0];
    end
  end

endmodule

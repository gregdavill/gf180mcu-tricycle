// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_rom #(
  parameter  int unsigned      DEPTH    = 16,
  parameter  int unsigned      WIDTH    = 8,
  parameter  int unsigned      INST_ID  = 0,
  parameter  int unsigned      SIG_W    = 32,
  parameter  logic [SIG_W-1:0] SIG_POLY = 32'h04C1_1DB7,
  parameter  logic [SIG_W-1:0] SIG_SEED = '1,
  parameter  logic [SIG_W-1:0] EXP_SIG  = '0,
  parameter  bit               EXP_LOAD = 1'b0,
  parameter  bit               CLK_GATE = 1'b0,
  localparam int unsigned      AW       = $clog2(DEPTH)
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
  input  logic             f_ce,
  input  logic [AW-1:0]    f_a,
  output logic [WIDTH-1:0] f_q,

  output logic             mbist_mode,

  output logic             m_clk,
  output logic             m_ce,
  output logic [AW-1:0]    m_a,
  input  logic [WIDTH-1:0] m_q
);

  // -- Parameters and checks --------------------------------------------------
  localparam int unsigned CTRL_W = mbist_pkg::RCTRL_LO + 2 * AW;
  localparam int unsigned STAT_W = mbist_pkg::RSTAT_FIXED + SIG_W;
  localparam int unsigned HI_LSB = mbist_pkg::RCTRL_LO + AW;

  localparam logic [CTRL_W-1:0] CTRL_RST =
    CTRL_W'({AW'(DEPTH - 1), AW'(0), 1'b1, 2'b00});

  if (WIDTH > SIG_W) begin : g_err_width
    mbist_rom_error_width_exceeds_sig_w u_err ();
  end
  if (AW > 15 || WIDTH > 255) begin : g_err_info
    mbist_rom_error_size_exceeds_mb_info u_err ();
  end

  // -- Control and status -----------------------------------------------------
  logic [CTRL_W-1:0] ctrl;
  logic              start_tgl, ack_t, pending;
  logic [STAT_W-1:0] status;
  logic [SIG_W-1:0]  exp_sig;

  logic             rst_n, en_s, start, ack_tgl;
  logic             busy, done, fail;
  logic [SIG_W-1:0] sig;
  logic             b_ce;
  logic [AW-1:0]    b_a;

  // -- IEEE 1500 wrapper ------------------------------------------------------
  mbist_1500 #(
    .DEPTH    (DEPTH),
    .WIDTH    (WIDTH),
    .INST_ID  (INST_ID),
    .CTRL_W   (CTRL_W),
    .CTRL_RST (CTRL_RST),
    .STAT_W   (STAT_W),
    .EXP_W    (SIG_W),
    .EXP_LOAD (EXP_LOAD),
    .EXP_RST  (EXP_SIG)
  ) u_wsp (
    .wrck       (wrck),
    .wrstn      (wrstn),
    .select_wir (select_wir),
    .capture_wr (capture_wr),
    .shift_wr   (shift_wr),
    .update_wr  (update_wr),
    .wsi        (wsi),
    .wso        (wso),
    .ctrl       (ctrl),
    .start_tgl  (start_tgl),
    .busy       (busy | pending),
    .ready      (done & ~pending),
    .status     (status),
    .exp        (exp_sig)
  );

  // -- Status and synchronisers -----------------------------------------------
  assign fail = done & (sig != exp_sig);

  assign status = {sig, fail, busy | pending, done};

  mbist_rst_sync u_rst (.clk(clk), .arst_n(wrstn), .rst_n(rst_n));

  mbist_sync u_en (
    .clk (clk), .rst_n (rst_n), .d (ctrl[mbist_pkg::RCTRL_EN]), .q (en_s)
  );

  mbist_req_sync u_start (
    .clk     (clk),
    .rst_n   (rst_n),
    .req_tgl (start_tgl),
    .accept  (en_s),
    .discard (~en_s),
    .pulse   (start),
    .ack_tgl (ack_tgl)
  );

  mbist_sync u_ack (.clk(wrck), .rst_n(wrstn), .d(ack_tgl), .q(ack_t));
  assign pending = start_tgl ^ ack_t;

  // -- ROM engine -------------------------------------------------------------
  mbist_rom_engine #(
    .DEPTH    (DEPTH),
    .WIDTH    (WIDTH),
    .SIG_W    (SIG_W),
    .SIG_POLY (SIG_POLY),
    .SIG_SEED (SIG_SEED)
  ) u_eng (
    .clk    (clk),
    .rst_n  (rst_n),
    .en     (en_s),
    .start  (start),
    .ud     (ctrl[mbist_pkg::RCTRL_UD]),
    .lo     (ctrl[mbist_pkg::RCTRL_LO +: AW]),
    .hi     (ctrl[HI_LSB +: AW]),
    .busy   (busy),
    .done   (done),
    .sig    (sig),
    .rom_ce (b_ce),
    .rom_a  (b_a),
    .rom_q  (m_q)
  );

  // -- ROM port muxing --------------------------------------------------------
  assign m_ce = en_s ? b_ce : f_ce;
  assign m_a  = en_s ? b_a  : f_a;
  assign f_q  = m_q;

  if (CLK_GATE) begin : g_cg
    mbist_icg u_cg (.clk (clk), .en (m_ce), .te (1'b0), .gclk (m_clk));
  end else begin : g_nocg
    assign m_clk = clk;
  end

  assign mbist_mode = en_s;

endmodule

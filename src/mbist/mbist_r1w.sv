// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_r1w #(
  parameter  int unsigned DEPTH      = 16,
  parameter  int unsigned WIDTH      = 8,
  parameter  int unsigned ROW_LSB    = 2,
  parameter  int unsigned INST_ID    = 0,
  parameter  bit          P2_CLK_MUX = 1'b1,
  localparam int unsigned AW         = $clog2(DEPTH),
  localparam int unsigned WE_W       = (WIDTH + 7) / 8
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

  output logic             mbist_mode,

  output logic             s_ce1,
  output logic [AW-1:0]    s_a1,
  output logic [WIDTH-1:0] s_d1,
  output logic [WE_W-1:0]  s_we1,
  input  logic [WIDTH-1:0] s_q1,
  output logic             s_clk2,
  output logic             s_ce2,
  output logic [AW-1:0]    s_a2,
  input  logic [WIDTH-1:0] s_q2
);

  // -- Control and status -----------------------------------------------------
  localparam int unsigned STAT_W = mbist_pkg::STAT_FIXED + AW + WIDTH;

  logic [mbist_pkg::CTRL_W-1:0] ctrl;
  logic                         start_tgl, ack_t, pending;
  logic [STAT_W-1:0]            status;

  logic             rst_n, en_s, clk_ready, start, ack_tgl;
  logic             busy, done, fail, halted;
  logic [2:0]       elem, opi;
  logic [AW-1:0]    addr, b_a;
  logic [WIDTH-1:0] fail_bits, b_d;
  logic [WE_W-1:0]  b_we;
  logic             b_ce, p2_on;
  logic [WIDTH-1:0] q2_r;

  // -- IEEE 1500 wrapper ------------------------------------------------------
  mbist_1500 #(
    .DEPTH   (DEPTH),
    .WIDTH   (WIDTH),
    .INST_ID (INST_ID)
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
    .ready      ((done | halted) & ~pending),
    .status     (status),
    /* verilator lint_off PINCONNECTEMPTY */
    .exp        ()
    /* verilator lint_on PINCONNECTEMPTY */
  );

  // -- Status and synchronisers -----------------------------------------------
  assign status = {fail_bits, addr, opi, elem, clk_ready, halted, fail,
                   busy | pending, done};

  mbist_rst_sync u_rst (.clk(clk), .arst_n(wrstn), .rst_n(rst_n));

  mbist_sync u_en (
    .clk (clk), .rst_n (rst_n), .d (ctrl[mbist_pkg::CTRL_EN]), .q (en_s)
  );

  mbist_req_sync u_start (
    .clk     (clk),
    .rst_n   (rst_n),
    .req_tgl (start_tgl),
    .accept  (en_s & clk_ready),
    .discard (~en_s),
    .pulse   (start),
    .ack_tgl (ack_tgl)
  );

  mbist_sync u_ack (.clk(wrck), .rst_n(wrstn), .d(ack_tgl), .q(ack_t));
  assign pending = start_tgl ^ ack_t;

  // -- March engine -----------------------------------------------------------
  mbist_engine #(
    .DEPTH   (DEPTH),
    .WIDTH   (WIDTH),
    .ROW_LSB (ROW_LSB)
  ) u_eng (
    .clk       (clk),
    .rst_n     (rst_n),
    .en        (en_s),
    .start     (start),
    .resume    (ctrl[mbist_pkg::CTRL_RESUME]),
    .sof       (ctrl[mbist_pkg::CTRL_SOF]),
    .chk       (ctrl[mbist_pkg::CTRL_CHK +: 2]),
    .alg       (ctrl[mbist_pkg::CTRL_ALG +: 2]),
    .bg_sel    (ctrl[mbist_pkg::CTRL_BGSEL +: 3]),
    .bg_col    (ctrl[mbist_pkg::CTRL_BGCOL]),
    .bg_row    (ctrl[mbist_pkg::CTRL_BGROW]),
    .busy      (busy),
    .done      (done),
    .fail      (fail),
    .halted    (halted),
    .elem      (elem),
    .opi       (opi),
    .addr      (addr),
    .fail_bits (fail_bits),
    .sram_ce   (b_ce),
    .sram_a    (b_a),
    .sram_d    (b_d),
    .sram_we   (b_we),
    .sram_q1   (s_q1),
    .sram_q2   (q2_r)
  );

  // -- Port muxing ------------------------------------------------------------
  assign s_ce1 = en_s ? b_ce : f_ce1;
  assign s_a1  = en_s ? b_a  : f_a1;
  assign s_d1  = en_s ? b_d  : f_d1;
  assign s_we1 = en_s ? b_we : f_we1;
  assign f_q1  = s_q1;

  logic bist2;

  if (P2_CLK_MUX) begin : g_p2mux
    logic f_on;
    mbist_clkmux u_cm2 (
      .clk_a   (f_clk2),
      .rst_a_n (f_rst2_n),
      .ce_a    (1'b1),
      .clk_b   (clk),
      .rst_b_n (rst_n),
      .ce_b    (1'b1),
      .sel     (en_s),
      .clk_o   (s_clk2),
      .a_on    (f_on),
      .b_on    (p2_on)
    );
    assign clk_ready = p2_on;
    assign bist2 = en_s | p2_on;
    logic unused_ok;
    assign unused_ok = f_on;
  end else begin : g_p2shared
    assign s_clk2 = clk;
    assign p2_on = 1'b0;
    assign clk_ready = 1'b1;
    assign bist2 = en_s;
    logic unused_ok;
    assign unused_ok = f_clk2 ^ f_rst2_n;
  end

  assign s_ce2 = bist2 ? b_ce : f_ce2;
  assign s_a2  = bist2 ? b_a  : f_a2;
  assign f_q2  = s_q2;

  always_ff @(posedge clk) if (bist2) q2_r <= s_q2;

  assign mbist_mode = en_s | p2_on;

endmodule

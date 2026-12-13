// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm #(
  parameter  int unsigned       NUM_PINS    = 16,
  parameter  int unsigned       IMEM_DEPTH  = 128,
  parameter  int unsigned       FIFO_DEPTH  = 128,
  parameter  int unsigned       XY_WIDTH    = 16,
  parameter  bit                WITH_DBG    = 1'b1,
  parameter  bit                WITH_MEMWIN = 1'b1,
  parameter  bit                IMEM_MACRO  = 1'b1,
  parameter  bit                FIFO_MACRO  = (FIFO_DEPTH >= 16),
  parameter  bit                MBIST       = 1'b0,
  parameter  int unsigned       INST_ID     = 0,
  parameter  int unsigned       COLMUX      = 4,
  parameter  int unsigned       FIFO_COLMUX = COLMUX,
  parameter  logic        [1:0] STREAM_RST  = 2'b00,
  localparam int unsigned       NP          = NUM_PINS,
  localparam int unsigned       PCW         = $clog2(IMEM_DEPTH),
  localparam int unsigned       CW          = $clog2(FIFO_DEPTH) + 1
) (
  input logic clk,
  input logic rst_n,

  input  logic        reg_req,
  input  logic        reg_we,
  input  logic [11:0] reg_addr,
  input  logic [31:0] reg_wdata,
  output logic        reg_ack,
  output logic [31:0] reg_rdata,

  input  logic        mem_req,
  input  logic        mem_we,
  input  logic [23:0] mem_addr,
  input  logic [ 3:0] mem_sel,
  input  logic [31:0] mem_wdata,
  output logic        mem_ack,
  output logic [31:0] mem_rdata,

  input  logic        txs_valid,
  input  logic [31:0] txs_data,
  output logic        txs_ready,
  output logic        tx_dreq,
  output logic        rxs_valid,
  output logic [31:0] rxs_data,
  input  logic        rxs_ready,
  output logic        rx_dreq,

  output logic [1:0] irq_o,

  output logic [NP-1:0] pin_o_rise,
  output logic [NP-1:0] pin_o_fall,
  output logic [NP-1:0] pin_oe,
  input  logic [NP-1:0] pin_i_rise,
  input  logic [NP-1:0] pin_i_fall,
  input  logic [NP-1:0] pin_raw,
  output logic          psm_clk_o,
  output logic          rst_psm_n_o,
  input  logic          clk_ext,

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

  // -- Parameter checks -------------------------------------------------------
  if (NP != 8 && NP != 16 && NP != 32) begin : g_bad_pins
    $error("psm: NUM_PINS must be 8, 16 or 32");
  end
  if (IMEM_DEPTH > 128) begin : g_bad_imem
    $error("psm: IMEM_DEPTH is at most 128 (7-bit addresses)");
  end

  assign psm_clk_o   = clk;
  assign rst_psm_n_o = rst_n;

  logic _unused;
  assign _unused = ^{pin_raw, clk_ext};

  // -- Internal nets ----------------------------------------------------------
  psm_pkg::cfg_t cfg;
  logic
      en,
      xmode,
      exec_v_next,
      xmode_next,
      decide_next,
      step,
      restart,
      exec_take,
      exec_busy,
      illegal_halt,
      stalled;
  logic [31:0] exec_word_next;
  logic [ 4:0] flags_set;
  logic [7:0] irqf_set, irqf_clr, irqf;
  logic [PCW-1:0] pc, core_a2, imem_a1, imem_ra;
  logic imem_we, imem_rd;
  logic [31:0] imem_d1, imem_q2;
  logic tx_push, tx_pop, tx_flush, rx_push, rx_pop, rx_flush;
  logic [31:0] tx_wdata, tx_head, rx_wdata, rx_head;
  logic [CW-1:0] tx_used, tx_avail, rx_used, rx_avail, tx_used_next, rx_used_next;
  logic tx_empty0, tx_empty1, rx_empty0, rx_empty1;
  logic _unused_fifo;
  assign _unused_fifo = ^{tx_used_next, rx_used_next, rx_empty0, rx_empty1};
  logic [XY_WIDTH-1:0] dbg_x, dbg_y, dbg_steps;
  logic [31:0] dbg_osr, dbg_isr;
  logic [5:0] dbg_ocnt, dbg_icnt;

  // -- Registers --------------------------------------------------------------
  psm_regs #(
    .NUM_PINS   (NUM_PINS),
    .IMEM_DEPTH (IMEM_DEPTH),
    .FIFO_DEPTH (FIFO_DEPTH),
    .XY_WIDTH   (XY_WIDTH),
    .WITH_DBG   (WITH_DBG),
    .WITH_MEMWIN(WITH_MEMWIN),
    .STREAM_RST (STREAM_RST)
  ) u_regs (
    .clk           (clk),
    .rst_n         (rst_n),
    .reg_req       (reg_req),
    .reg_we        (reg_we),
    .reg_addr      (reg_addr),
    .reg_wdata     (reg_wdata),
    .reg_ack       (reg_ack),
    .reg_rdata     (reg_rdata),
    .mem_req       (mem_req),
    .mem_we        (mem_we),
    .mem_addr      (mem_addr),
    .mem_sel       (mem_sel),
    .mem_wdata     (mem_wdata),
    .mem_ack       (mem_ack),
    .mem_rdata     (mem_rdata),
    .txs_valid     (txs_valid),
    .txs_data      (txs_data),
    .txs_ready     (txs_ready),
    .tx_dreq       (tx_dreq),
    .rxs_valid     (rxs_valid),
    .rxs_data      (rxs_data),
    .rxs_ready     (rxs_ready),
    .rx_dreq       (rx_dreq),
    .irq_o         (irq_o),
    .cfg           (cfg),
    .en            (en),
    .xmode         (xmode),
    .exec_v_next   (exec_v_next),
    .xmode_next    (xmode_next),
    .decide_next   (decide_next),
    .step          (step),
    .restart       (restart),
    .exec_word_next(exec_word_next),
    .exec_take     (exec_take),
    .exec_busy     (exec_busy),
    .illegal_halt  (illegal_halt),
    .flags_set     (flags_set),
    .irqf_set      (irqf_set),
    .irqf_clr      (irqf_clr),
    .irqf          (irqf),
    .pc            (pc),
    .stalled       (stalled),
    .dbg_x         (dbg_x),
    .dbg_y         (dbg_y),
    .dbg_osr       (dbg_osr),
    .dbg_isr       (dbg_isr),
    .dbg_ocnt      (dbg_ocnt),
    .dbg_icnt      (dbg_icnt),
    .dbg_steps     (dbg_steps),
    .imem_we       (imem_we),
    .imem_a1       (imem_a1),
    .imem_d1       (imem_d1),
    .imem_rd       (imem_rd),
    .imem_ra       (imem_ra),
    .imem_q2       (imem_q2),
    .tx_push       (tx_push),
    .tx_wdata      (tx_wdata),
    .tx_used       (tx_used),
    .tx_flush      (tx_flush),
    .rx_pop        (rx_pop),
    .rx_avail      (rx_avail),
    .rx_head       (rx_head),
    .rx_flush      (rx_flush)
  );

  // -- Core -------------------------------------------------------------------
  psm_core #(
    .NUM_PINS  (NUM_PINS),
    .IMEM_DEPTH(IMEM_DEPTH),
    .FIFO_DEPTH(FIFO_DEPTH),
    .XY_WIDTH  (XY_WIDTH)
  ) u_core (
    .clk           (clk),
    .rst_n         (rst_n),
    .cfg           (cfg),
    .en            (en),
    .xmode         (xmode),
    .exec_v_next   (exec_v_next),
    .xmode_next    (xmode_next),
    .decide_next   (decide_next),
    .step          (step),
    .restart       (restart),
    .exec_word_next(exec_word_next),
    .exec_take     (exec_take),
    .exec_busy     (exec_busy),
    .illegal_halt  (illegal_halt),
    .flags_set     (flags_set),
    .irqf_set      (irqf_set),
    .irqf_clr      (irqf_clr),
    .irqf          (irqf),
    .imem_a2       (core_a2),
    .imem_q2       (imem_q2),
    .imem_bus      (imem_rd),
    .imem_we       (imem_we),
    .imem_wa       (imem_a1),
    .tx_avail      (tx_avail),
    .tx_empty0     (tx_empty0),
    .tx_empty1     (tx_empty1),
    .tx_head       (tx_head),
    .tx_pop        (tx_pop),
    .rx_used       (rx_used),
    .rx_pop        (rx_pop),
    .rx_flush      (rx_flush),
    .rx_push       (rx_push),
    .rx_wdata      (rx_wdata),
    .pin_o_rise    (pin_o_rise),
    .pin_o_fall    (pin_o_fall),
    .pin_oe        (pin_oe),
    .pin_i_rise    (pin_i_rise),
    .pin_i_fall    (pin_i_fall),
    .pc            (pc),
    .stalled       (stalled),
    .dbg_x         (dbg_x),
    .dbg_y         (dbg_y),
    .dbg_osr       (dbg_osr),
    .dbg_isr       (dbg_isr),
    .dbg_ocnt      (dbg_ocnt),
    .dbg_icnt      (dbg_icnt),
    .dbg_steps     (dbg_steps)
  );

  // -- Memories and FIFOs -----------------------------------------------------
  logic ws_imem_tx, ws_tx_rx;
  logic [2:0] mbist_on;
  assign mbist_mode = |mbist_on;

  psm_ram #(
    .DEPTH  (IMEM_DEPTH),
    .MACRO  (IMEM_MACRO),
    .MBIST  (MBIST),
    .INST_ID(INST_ID),
    .COLMUX (COLMUX)
  ) u_imem (
    .clk       (clk),
    .we1       (imem_we),
    .a1        (imem_a1),
    .d1        (imem_d1),
    .a2        (imem_rd ? imem_ra : core_a2),
    .q2        (imem_q2),
    .wrck      (wrck),
    .wrstn     (wrstn),
    .select_wir(select_wir),
    .capture_wr(capture_wr),
    .shift_wr  (shift_wr),
    .update_wr (update_wr),
    .wsi       (wsi),
    .wso       (ws_imem_tx),
    .mbist_mode(mbist_on[0])
  );

  psm_fifo #(
    .DEPTH  (FIFO_DEPTH),
    .MACRO  (FIFO_MACRO),
    .MBIST  (MBIST),
    .INST_ID(INST_ID + 1),
    .COLMUX (FIFO_COLMUX)
  ) u_tx (
    .clk       (clk),
    .rst_n     (rst_n),
    .flush     (tx_flush),
    .push      (tx_push),
    .wdata     (tx_wdata),
    .used      (tx_used),
    .used_next (tx_used_next),
    .pop       (tx_pop),
    .avail     (tx_avail),
    .empty0    (tx_empty0),
    .empty1    (tx_empty1),
    .head      (tx_head),
    .wrck      (wrck),
    .wrstn     (wrstn),
    .select_wir(select_wir),
    .capture_wr(capture_wr),
    .shift_wr  (shift_wr),
    .update_wr (update_wr),
    .wsi       (ws_imem_tx),
    .wso       (ws_tx_rx),
    .mbist_mode(mbist_on[1])
  );

  psm_fifo #(
    .DEPTH  (FIFO_DEPTH),
    .MACRO  (FIFO_MACRO),
    .MBIST  (MBIST),
    .INST_ID(INST_ID + 2),
    .COLMUX (FIFO_COLMUX)
  ) u_rx (
    .clk       (clk),
    .rst_n     (rst_n),
    .flush     (rx_flush),
    .push      (rx_push),
    .wdata     (rx_wdata),
    .used      (rx_used),
    .used_next (rx_used_next),
    .pop       (rx_pop),
    .avail     (rx_avail),
    .empty0    (rx_empty0),
    .empty1    (rx_empty1),
    .head      (rx_head),
    .wrck      (wrck),
    .wrstn     (wrstn),
    .select_wir(select_wir),
    .capture_wr(capture_wr),
    .shift_wr  (shift_wr),
    .update_wr (update_wr),
    .wsi       (ws_tx_rx),
    .wso       (wso),
    .mbist_mode(mbist_on[2])
  );

endmodule

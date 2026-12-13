// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_sbus #(
  parameter  int unsigned       NUM_PINS    = 16,
  parameter  int unsigned       IMEM_DEPTH  = 128,
  parameter  int unsigned       FIFO_DEPTH  = 128,
  parameter  int unsigned       XY_WIDTH    = 16,
  parameter  bit                WITH_DBG    = 1'b1,
  parameter  bit                WITH_MEMWIN = 1'b1,
  parameter  bit                MBIST       = 1'b0,
  parameter  int unsigned       INST_ID     = 0,
  parameter  int unsigned       COLMUX      = 4,
  parameter  int unsigned       FIFO_COLMUX = COLMUX,
  parameter  int unsigned       WAIT_MAX    = 4095,
  parameter  logic        [1:0] STREAM_RST  = 2'b00,
  localparam int unsigned       NP          = NUM_PINS
) (
  input logic clk,
  input logic rst_n,

  input  logic reg_rx_vld,
  input  logic reg_rx,
  output logic reg_tx_vld,
  output logic reg_tx,

  input  logic mem_rx_vld,
  input  logic mem_rx,
  output logic mem_tx_vld,
  output logic mem_tx,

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

  // -- Register port ----------------------------------------------------------
  logic r_stb, r_we, r_wbeat, r_d, r_rbeat, r_rsp_end, r_ack;
  logic [3:0] r_sel;
  logic [11:0] r_adr;
  logic [4:0] r_bidx;
  logic [31:0] r_buf, r_rdata;
  logic r_ack_p, m_ack_p, r_to, m_to;
  logic r_err, m_err;
  logic psm_rst_n;

  sbus_port #(
    .AW(10),
    .DW(32)
  ) u_reg_port (
    .clk    (clk),
    .rst_n  (rst_n),
    .rx_vld (reg_rx_vld),
    .rx     (reg_rx),
    .tx_vld (reg_tx_vld),
    .tx     (reg_tx),
    .stb    (r_stb),
    .we     (r_we),
    .sel    (r_sel),
    .adr    (r_adr),
    .wbeat  (r_wbeat),
    .d      (r_d),
    .rbeat  (r_rbeat),
    .bidx   (r_bidx),
    .rsp_end(r_rsp_end),
    .ack    (r_ack_p),
    .err    (r_err),
    .q      (r_buf[r_bidx])
  );

  always_ff @(posedge clk) begin
    if (r_wbeat) begin
      r_buf[r_bidx] <= r_d;
    end
    if (r_stb && r_ack && !r_we) begin
      r_buf <= r_rdata;
    end
  end

  // -- Memory port ------------------------------------------------------------
  logic m_stb, m_we, m_wbeat, m_d, m_rbeat, m_rsp_end, m_ack;
  logic [3:0] m_sel;
  logic [23:0] m_adr;
  logic [4:0] m_bidx;
  logic [31:0] m_buf, m_rdata;

  if (WITH_MEMWIN) begin : g_mem_port
    sbus_port #(
      .AW(22),
      .DW(32)
    ) u_mem_port (
      .clk    (clk),
      .rst_n  (rst_n),
      .rx_vld (mem_rx_vld),
      .rx     (mem_rx),
      .tx_vld (mem_tx_vld),
      .tx     (mem_tx),
      .stb    (m_stb),
      .we     (m_we),
      .sel    (m_sel),
      .adr    (m_adr),
      .wbeat  (m_wbeat),
      .d      (m_d),
      .rbeat  (m_rbeat),
      .bidx   (m_bidx),
      .rsp_end(m_rsp_end),
      .ack    (m_ack_p),
      .err    (m_err),
      .q      (m_buf[m_bidx])
    );

    always_ff @(posedge clk) begin
      if (m_wbeat) begin
        m_buf[m_bidx] <= m_d;
      end
      if (m_stb && m_ack && !m_we) begin
        m_buf <= m_rdata;
      end
    end
  end else begin : g_no_mem_port
    assign {mem_tx_vld, mem_tx}                            = 2'b00;
    assign {m_stb, m_we, m_wbeat, m_d, m_rbeat, m_rsp_end} = '0;
    assign {m_sel, m_adr, m_bidx, m_buf}                   = '0;
    logic _unused_mem;
    assign _unused_mem = ^{mem_rx_vld, mem_rx, m_ack, m_rdata, m_wbeat, m_d, m_bidx};
  end

  // -- Timeout watchdog -------------------------------------------------------
  logic [11:0] wait_cnt;
  logic to_f;
  wire r_wait = r_stb && !r_ack;
  wire m_wait = m_stb && !m_ack;
  wire expire = wait_cnt == 12'(WAIT_MAX);
  wire held = !psm_rst_n;
  assign r_to    = r_wait && expire;
  assign m_to    = m_wait && expire && !r_to;
  assign r_err   = r_to || (r_stb && held);
  assign m_err   = m_to || (m_stb && held);
  assign r_ack_p = r_ack || r_err;
  assign m_ack_p = m_ack || m_err;

  wire to_clr = r_stb && r_ack && r_we && r_adr == psm_pkg::R_STATUS && r_buf[12];

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wait_cnt <= '0;
      to_f     <= 1'b0;
    end else begin
      wait_cnt <= ((r_wait || m_wait) && !r_to && !m_to && !held) ? wait_cnt + 12'd1 : 12'd0;
      if (r_to || m_to) begin
        to_f <= 1'b1;
      end else if (to_clr) begin
        to_f <= 1'b0;
      end
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      psm_rst_n <= 1'b0;
    end else begin
      psm_rst_n <= !mbist_mode;
    end
  end

  // -- PSM instance -----------------------------------------------------------
  logic [31:0] r_rdata_psm;
  assign r_rdata = r_rdata_psm | ((r_adr == psm_pkg::R_STATUS && to_f) ? 32'h1000 : 32'h0);

  logic _unused;
  assign _unused = ^{r_sel, r_rbeat, r_rsp_end, m_rbeat, m_rsp_end};

  psm #(
    .NUM_PINS   (NUM_PINS),
    .IMEM_DEPTH (IMEM_DEPTH),
    .FIFO_DEPTH (FIFO_DEPTH),
    .XY_WIDTH   (XY_WIDTH),
    .WITH_DBG   (WITH_DBG),
    .WITH_MEMWIN(WITH_MEMWIN),
    .MBIST      (MBIST),
    .INST_ID    (INST_ID),
    .COLMUX     (COLMUX),
    .FIFO_COLMUX(FIFO_COLMUX),
    .STREAM_RST (STREAM_RST)
  ) u_psm (
    .clk        (clk),
    .rst_n      (psm_rst_n),
    .reg_req    (r_stb),
    .reg_we     (r_we),
    .reg_addr   (r_adr),
    .reg_wdata  (r_buf),
    .reg_ack    (r_ack),
    .reg_rdata  (r_rdata_psm),
    .mem_req    (m_stb),
    .mem_we     (m_we),
    .mem_addr   (m_adr),
    .mem_sel    (m_sel),
    .mem_wdata  (m_buf),
    .mem_ack    (m_ack),
    .mem_rdata  (m_rdata),
    .txs_valid  (txs_valid),
    .txs_data   (txs_data),
    .txs_ready  (txs_ready),
    .tx_dreq    (tx_dreq),
    .rxs_valid  (rxs_valid),
    .rxs_data   (rxs_data),
    .rxs_ready  (rxs_ready),
    .rx_dreq    (rx_dreq),
    .irq_o      (irq_o),
    .pin_o_rise (pin_o_rise),
    .pin_o_fall (pin_o_fall),
    .pin_oe     (pin_oe),
    .pin_i_rise (pin_i_rise),
    .pin_i_fall (pin_i_fall),
    .pin_raw    (pin_raw),
    .psm_clk_o  (psm_clk_o),
    .rst_psm_n_o(rst_psm_n_o),
    .clk_ext    (clk_ext),
    .wrck       (wrck),
    .wrstn      (wrstn),
    .select_wir (select_wir),
    .capture_wr (capture_wr),
    .shift_wr   (shift_wr),
    .update_wr  (update_wr),
    .wsi        (wsi),
    .wso        (wso),
    .mbist_mode (mbist_mode)
  );

endmodule

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_psm #(
  parameter int unsigned NUM_PINS = 16,
  parameter bit          WITH_DBG = 1'b1
) (
  input  wire                 clk,
  input  wire                 rst_n,
  input  wire                 sbus_tx_vld,
  input  wire                 sbus_tx,
  output logic                sbus_rx_vld,
  output logic                sbus_rx,
  input  wire                 txs_valid,
  input  wire  [        31:0] txs_data,
  output logic                txs_ready,
  output logic                tx_dreq,
  output logic                rxs_valid,
  output logic [        31:0] rxs_data,
  input  wire                 rxs_ready,
  output logic                rx_dreq,
  output logic [         1:0] irq,
  output logic [NUM_PINS-1:0] pin_o_rise,
  output logic [NUM_PINS-1:0] pin_o_fall,
  output logic [NUM_PINS-1:0] pin_oe,
  input  wire  [NUM_PINS-1:0] pin_ext,
  output logic [NUM_PINS-1:0] pad,
  output logic                mbist_mode
);

  logic [NUM_PINS-1:0] q_r, q_f, q_oe, i_r, i_f, f_n;
  logic mem_tx_vld, mem_tx, psm_clk, rst_psm_n, wso;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      q_r  <= '0;
      q_f  <= '0;
      q_oe <= '0;
      i_r  <= '0;
      i_f  <= '0;
    end else begin
      q_r  <= pin_o_rise;
      q_f  <= pin_o_fall;
      q_oe <= pin_oe;
      i_r  <= (q_oe & q_f) | (~q_oe & pin_ext);
      i_f  <= f_n;
    end
  end

  always_ff @(negedge clk or negedge rst_n) begin
    if (!rst_n) begin
      f_n <= '0;
    end else begin
      f_n <= (q_oe & q_r) | (~q_oe & pin_ext);
    end
  end

  assign pad = (q_oe & (clk ? q_r : q_f)) | (~q_oe & pin_ext);

  psm_sbus #(
    .NUM_PINS   (NUM_PINS),
    .IMEM_DEPTH (128),
    .FIFO_DEPTH (128),
    .WITH_DBG   (WITH_DBG),
    .WITH_MEMWIN(1'b0),
    .MBIST      (1'b0),
    .INST_ID    (0),
    .COLMUX     (2),
    .FIFO_COLMUX(1),
    .STREAM_RST (2'b11)
  ) u_dut (
    .clk        (clk),
    .rst_n      (rst_n),
    .reg_rx_vld (sbus_tx_vld),
    .reg_rx     (sbus_tx),
    .reg_tx_vld (sbus_rx_vld),
    .reg_tx     (sbus_rx),
    .mem_rx_vld (1'b0),
    .mem_rx     (1'b0),
    .mem_tx_vld (mem_tx_vld),
    .mem_tx     (mem_tx),
    .txs_valid  (txs_valid),
    .txs_data   (txs_data),
    .txs_ready  (txs_ready),
    .tx_dreq    (tx_dreq),
    .rxs_valid  (rxs_valid),
    .rxs_data   (rxs_data),
    .rxs_ready  (rxs_ready),
    .rx_dreq    (rx_dreq),
    .irq_o      (irq),
    .pin_o_rise (pin_o_rise),
    .pin_o_fall (pin_o_fall),
    .pin_oe     (pin_oe),
    .pin_i_rise (i_r),
    .pin_i_fall (i_f),
    .pin_raw    ('0),
    .psm_clk_o  (psm_clk),
    .rst_psm_n_o(rst_psm_n),
    .clk_ext    (1'b0),
    .wrck       (1'b0),
    .wrstn      (1'b0),
    .select_wir (1'b0),
    .capture_wr (1'b0),
    .shift_wr   (1'b0),
    .update_wr  (1'b0),
    .wsi        (1'b0),
    .wso        (wso),
    .mbist_mode (mbist_mode)
  );

endmodule

`default_nettype wire

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module psm_mem #(
    parameter int unsigned NUM_PINS = 16,
    parameter int unsigned INST_ID  = 0,
    parameter bit          WITH_DBG = 1'b1,
    parameter int unsigned SRAM_COLMUX = 4,
    parameter int unsigned SRAM_FIFO_COLMUX = SRAM_COLMUX
) (
    input logic clk,
    input logic rst_n,

    input  logic psm_rx_vld,
    input  logic psm_rx,
    output logic psm_tx_vld,
    output logic psm_tx,

    input  logic reg_rx_vld,
    input  logic reg_rx,
    output logic reg_tx_vld,
    output logic reg_tx,
    input  logic mem_rx_vld,
    input  logic mem_rx,
    output logic mem_tx_vld,
    output logic mem_tx,

    output logic [1:0] irq_o,

    output logic [NUM_PINS-1:0] pin_o_rise,
    output logic [NUM_PINS-1:0] pin_o_fall,
    output logic [NUM_PINS-1:0] pin_oe,
    input  logic [NUM_PINS-1:0] pin_i_rise,
    input  logic [NUM_PINS-1:0] pin_i_fall,

    input  logic wrck,
    input  logic wrstn,
    input  logic select_wir,
    input  logic capture_wr,
    input  logic shift_wr,
    input  logic update_wr,
    input  logic wsi,
    output logic wso
);

    logic        mbist;
    logic        txs_valid, txs_ready, rxs_valid, rxs_ready, tx_dreq, rx_dreq;
    logic [31:0] txs_data, rxs_data;
    logic        clk_o, rst_o, memwin_tx_vld, memwin_tx;

    // -- PSM instance ---------------------------------------------------------
    psm_sbus #(
        .NUM_PINS   (NUM_PINS),
        .IMEM_DEPTH (128),
        .FIFO_DEPTH (128),
        .WITH_DBG   (WITH_DBG),
        .WITH_MEMWIN(1'b0),
        .MBIST      (1'b1),
        .INST_ID    (INST_ID),
        .COLMUX     (SRAM_COLMUX),
        .FIFO_COLMUX(SRAM_FIFO_COLMUX),
        .STREAM_RST (2'b11)
    ) u_sbus (
        .clk  (clk),
        .rst_n(rst_n),

        .reg_rx_vld(psm_rx_vld),
        .reg_rx    (psm_rx),
        .reg_tx_vld(psm_tx_vld),
        .reg_tx    (psm_tx),
        .mem_rx_vld(1'b0),
        .mem_rx    (1'b0),
        .mem_tx_vld(memwin_tx_vld),
        .mem_tx    (memwin_tx),

        .txs_valid(txs_valid),
        .txs_data (txs_data),
        .txs_ready(txs_ready),
        .tx_dreq  (tx_dreq),
        .rxs_valid(rxs_valid),
        .rxs_data (rxs_data),
        .rxs_ready(rxs_ready),
        .rx_dreq  (rx_dreq),

        .irq_o(irq_o),

        .pin_o_rise (pin_o_rise),
        .pin_o_fall (pin_o_fall),
        .pin_oe     (pin_oe),
        .pin_i_rise (pin_i_rise),
        .pin_i_fall (pin_i_fall),
        .pin_raw    ('0),
        .psm_clk_o  (clk_o),
        .rst_psm_n_o(rst_o),
        .clk_ext    (1'b0),

        .wrck      (wrck),
        .wrstn     (wrstn),
        .select_wir(select_wir),
        .capture_wr(capture_wr),
        .shift_wr  (shift_wr),
        .update_wr (update_wr),
        .wsi       (wsi),
        .wso       (wso),
        .mbist_mode(mbist)
    );

    // -- Memory bridge --------------------------------------------------------
    psm_mem_bridge u_bridge (
        .clk  (clk),
        .rst_n(rst_n),

        .reg_rx_vld(reg_rx_vld),
        .reg_rx    (reg_rx),
        .reg_tx_vld(reg_tx_vld),
        .reg_tx    (reg_tx),
        .mem_rx_vld(mem_rx_vld),
        .mem_rx    (mem_rx),
        .mem_tx_vld(mem_tx_vld),
        .mem_tx    (mem_tx),

        .txs_valid(txs_valid),
        .txs_data (txs_data),
        .txs_ready(txs_ready),
        .rxs_valid(rxs_valid),
        .rxs_data (rxs_data),
        .rxs_ready(rxs_ready)
    );

    logic _unused;
    assign _unused = &{1'b0, mbist, tx_dreq, rx_dreq, clk_o, rst_o, memwin_tx_vld, memwin_tx};

endmodule

`default_nettype wire

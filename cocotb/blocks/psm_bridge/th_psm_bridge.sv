// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_psm_bridge (
  input  wire         clk,
  input  wire         rst_n,
  input  wire         sbus_tx_vld,
  input  wire         sbus_tx,
  output logic        sbus_rx_vld,
  output logic        sbus_rx,
  input  wire         mem_tx_vld,
  input  wire         mem_tx,
  output logic        mem_rx_vld,
  output logic        mem_rx,
  output logic        txs_valid,
  output logic [31:0] txs_data,
  input  wire         txs_ready,
  input  wire         rxs_valid,
  input  wire  [31:0] rxs_data,
  output logic        rxs_ready
);

  psm_mem_bridge u_dut (
    .clk       (clk),
    .rst_n     (rst_n),
    .reg_rx_vld(sbus_tx_vld),
    .reg_rx    (sbus_tx),
    .reg_tx_vld(sbus_rx_vld),
    .reg_tx    (sbus_rx),
    .mem_rx_vld(mem_tx_vld),
    .mem_rx    (mem_tx),
    .mem_tx_vld(mem_rx_vld),
    .mem_tx    (mem_rx),
    .txs_valid (txs_valid),
    .txs_data  (txs_data),
    .txs_ready (txs_ready),
    .rxs_valid (rxs_valid),
    .rxs_data  (rxs_data),
    .rxs_ready (rxs_ready)
  );

endmodule

`default_nettype wire

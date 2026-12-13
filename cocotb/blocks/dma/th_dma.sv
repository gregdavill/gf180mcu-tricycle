// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_dma (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        sbus_tx_vld,
  input  wire        sbus_tx,
  output logic       sbus_rx_vld,
  output logic       sbus_rx,
  input  wire  [4:1] trig,
  output logic [1:0] irq,
  output logic       m_req,
  output logic [3:0] m_idx,
  output logic       m_mem,
  output logic       m_gnt,
  output logic       m_err,
  output logic       r10_tx_vld,
  output logic       r10_tx,
  input  wire        r10_rx_vld,
  input  wire        r10_rx,
  output logic       m16_tx_vld,
  output logic       m16_tx,
  input  wire        m16_rx_vld,
  input  wire        m16_rx,
  output logic       r3_tx_vld,
  output logic       r3_tx,
  input  wire        r3_rx_vld,
  input  wire        r3_rx,
  output logic       r5_tx_vld,
  output logic       r5_tx,
  input  wire        r5_rx_vld,
  input  wire        r5_rx
);

  localparam logic [31:0] PRESENT = 32'h0001_0428;

  logic x_req[1];
  logic [3:0] x_idx[1];
  logic x_mem[1];
  logic x_gnt[1];
  logic x_err[1];
  logic x_tx_vld[1];
  logic x_tx[1];
  logic x_rx_vld[1];
  logic x_rx[1];
  logic s_rx_vld[32];
  logic s_rx[32];
  logic s_tx_vld[32];
  logic s_tx[32];
  logic s_dbg[32];

  assign m_req = x_req[0];
  assign m_idx = x_idx[0];
  assign m_mem = x_mem[0];
  assign m_gnt = x_gnt[0];
  assign m_err = x_err[0];

  dma u_dut (
    .clk_i   (clk),
    .rst_n   (rst_n),
    .rx_vld  (sbus_tx_vld),
    .rx      (sbus_tx),
    .tx_vld  (sbus_rx_vld),
    .tx      (sbus_rx),
    .m_req   (x_req[0]),
    .m_idx   (x_idx[0]),
    .m_mem   (x_mem[0]),
    .m_gnt   (x_gnt[0]),
    .m_err   (x_err[0]),
    .m_tx_vld(x_tx_vld[0]),
    .m_tx    (x_tx[0]),
    .m_rx_vld(x_rx_vld[0]),
    .m_rx    (x_rx[0]),
    .trig    (trig),
    .irq     (irq)
  );

  sbus_xbar #(
    .N      (1),
    .PRESENT(PRESENT)
  ) u_xbar (
    .clk     (clk),
    .rst_n   (rst_n),
    .m_req   (x_req),
    .m_idx   (x_idx),
    .m_mem   (x_mem),
    .m_gnt   (x_gnt),
    .m_err   (x_err),
    .m_tx_vld(x_tx_vld),
    .m_tx    (x_tx),
    .m_rx_vld(x_rx_vld),
    .m_rx    (x_rx),
    .s_rx_vld(s_rx_vld),
    .s_rx    (s_rx),
    .s_tx_vld(s_tx_vld),
    .s_tx    (s_tx),
    .s_dbg   (s_dbg)
  );

  for (genvar k = 0; k < 32; k++) begin : g_off
    if (!PRESENT[k]) begin : g
      assign s_tx_vld[k] = 1'b0;
      assign s_tx[k]     = 1'b0;
    end
  end

  assign r10_tx_vld   = s_rx_vld[10];
  assign r10_tx       = s_rx[10];
  assign s_tx_vld[10] = r10_rx_vld;
  assign s_tx[10]     = r10_rx;
  assign m16_tx_vld   = s_rx_vld[16];
  assign m16_tx       = s_rx[16];
  assign s_tx_vld[16] = m16_rx_vld;
  assign s_tx[16]     = m16_rx;
  assign r3_tx_vld    = s_rx_vld[3];
  assign r3_tx        = s_rx[3];
  assign s_tx_vld[3]  = r3_rx_vld;
  assign s_tx[3]      = r3_rx;
  assign r5_tx_vld    = s_rx_vld[5];
  assign r5_tx        = s_rx[5];
  assign s_tx_vld[5]  = r5_rx_vld;
  assign s_tx[5]      = r5_rx;

endmodule

`default_nettype wire

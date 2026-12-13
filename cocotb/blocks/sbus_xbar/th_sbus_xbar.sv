// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_sbus_xbar (
  input  wire         clk,
  input  wire         rst_n,
  input  wire  [ 4:0] m_req,
  input  wire  [19:0] m_idx,
  input  wire  [ 4:0] m_mem,
  output logic [ 4:0] m_gnt,
  output logic [ 4:0] m_err,
  input  wire  [ 4:0] m_tx_vld,
  input  wire  [ 4:0] m_tx,
  output logic [ 4:0] m_rx_vld,
  output logic [ 4:0] m_rx,
  output logic [31:0] s_tx_vld,
  output logic [31:0] s_tx,
  output logic [31:0] s_dbg,
  input  wire  [31:0] s_rx_vld,
  input  wire  [31:0] s_rx
);

  localparam int N = 5;
  localparam logic [31:0] PRESENT = 32'h0202_8027;
  localparam logic [31:0] DBG = 32'h0000_0010;

  logic x_m_req[N];
  logic [3:0] x_m_idx[N];
  logic x_m_mem[N];
  logic x_m_gnt[N];
  logic x_m_err[N];
  logic x_m_tx_vld[N];
  logic x_m_tx[N];
  logic x_m_rx_vld[N];
  logic x_m_rx[N];

  for (genvar m = 0; m < N; m++) begin : g_m
    assign x_m_req[m]    = m_req[m];
    assign x_m_idx[m]    = m_idx[4*m+:4];
    assign x_m_mem[m]    = m_mem[m];
    assign x_m_tx_vld[m] = m_tx_vld[m];
    assign x_m_tx[m]     = m_tx[m];
    assign m_gnt[m]      = x_m_gnt[m];
    assign m_err[m]      = x_m_err[m];
    assign m_rx_vld[m]   = x_m_rx_vld[m];
    assign m_rx[m]       = x_m_rx[m];
  end

  logic x_s_tx_vld[32];
  logic x_s_tx[32];
  logic x_s_dbg[32];
  logic x_s_rx_vld[32];
  logic x_s_rx[32];

  for (genvar s = 0; s < 32; s++) begin : g_s
    assign s_tx_vld[s]   = x_s_tx_vld[s];
    assign s_tx[s]       = x_s_tx[s];
    assign s_dbg[s]      = x_s_dbg[s];
    assign x_s_rx_vld[s] = PRESENT[s] && s_rx_vld[s];
    assign x_s_rx[s]     = PRESENT[s] && s_rx[s];
  end

  sbus_xbar #(
    .N      (N),
    .PRESENT(PRESENT),
    .DBG    (DBG)
  ) u_dut (
    .clk     (clk),
    .rst_n   (rst_n),
    .m_req   (x_m_req),
    .m_idx   (x_m_idx),
    .m_mem   (x_m_mem),
    .m_gnt   (x_m_gnt),
    .m_err   (x_m_err),
    .m_tx_vld(x_m_tx_vld),
    .m_tx    (x_m_tx),
    .m_rx_vld(x_m_rx_vld),
    .m_rx    (x_m_rx),
    .s_rx_vld(x_s_tx_vld),
    .s_rx    (x_s_tx),
    .s_tx_vld(x_s_rx_vld),
    .s_tx    (x_s_rx),
    .s_dbg   (x_s_dbg)
  );

endmodule

`default_nettype wire

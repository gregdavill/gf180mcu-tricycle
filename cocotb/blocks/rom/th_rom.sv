// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_rom (
  input  wire  clk,
  input  wire  rst_n,
  input  wire  sbus_tx_vld,
  input  wire  sbus_tx,
  output logic sbus_rx_vld,
  output logic sbus_rx
);

  logic wso, mbist_mode;

  rom_sbus u_dut (
    .clk_i     (clk),
    .rst_n     (rst_n),
    .rx_vld    (sbus_tx_vld),
    .rx        (sbus_tx),
    .tx_vld    (sbus_rx_vld),
    .tx        (sbus_rx),
    .wrck      (1'b0),
    .wrstn     (1'b0),
    .select_wir(1'b0),
    .capture_wr(1'b0),
    .shift_wr  (1'b0),
    .update_wr (1'b0),
    .wsi       (1'b0),
    .wso       (wso),
    .mbist_mode(mbist_mode)
  );

  logic _unused;
  assign _unused = &{1'b0, wso, mbist_mode};

endmodule

`default_nettype wire

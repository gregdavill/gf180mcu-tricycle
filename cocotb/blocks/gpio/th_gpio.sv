// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_gpio #(
  parameter int                  GPIO_NUM = 32,
  parameter logic [GPIO_NUM-1:0] INIT_ALT = '0,
  parameter logic [GPIO_NUM-1:0] INIT_PU  = '0
) (
  input  wire                 clk,
  input  wire                 rst_n,
  input  wire                 sbus_tx_vld,
  input  wire                 sbus_tx,
  output logic                sbus_rx_vld,
  output logic                sbus_rx,
  input  wire  [GPIO_NUM-1:0] pin_in,
  input  wire  [GPIO_NUM-1:0] alt_out,
  input  wire  [GPIO_NUM-1:0] alt_dir,
  output logic [GPIO_NUM-1:0] alt_in,
  output logic [GPIO_NUM-1:0] alt,
  output logic [GPIO_NUM-1:0] pad_out,
  output logic [GPIO_NUM-1:0] pad_dir,
  output logic [GPIO_NUM-1:0] pad_pu,
  output logic [GPIO_NUM-1:0] pad_pd,
  output logic [GPIO_NUM-1:0] pad_slew,
  output logic [GPIO_NUM-1:0] pad_schmit,
  output logic [         3:0] irq
);

  gpio #(
    .GPIO_NUM(GPIO_NUM),
    .INIT_ALT(INIT_ALT),
    .INIT_PU (INIT_PU)
  ) u_dut (
    .clk_i      (clk),
    .rst_n      (rst_n),
    .rx_vld     (sbus_tx_vld),
    .rx         (sbus_tx),
    .tx_vld     (sbus_rx_vld),
    .tx         (sbus_rx),
    .alt_in_o   (alt_in),
    .alt_out_i  (alt_out),
    .alt_dir_i  (alt_dir),
    .io_alt_o   (alt),
    .io_out_o   (pad_out),
    .io_dir_o   (pad_dir),
    .io_in_i    (pin_in),
    .io_pu_o    (pad_pu),
    .io_pd_o    (pad_pd),
    .io_slew_o  (pad_slew),
    .io_schmit_o(pad_schmit),
    .irq_o      (irq)
  );

endmodule

`default_nettype wire

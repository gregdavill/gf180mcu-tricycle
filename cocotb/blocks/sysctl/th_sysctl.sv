// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_sysctl #(
  parameter int unsigned PRE_BITS = 8
) (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        sbus_tx_vld,
  input  wire        sbus_tx,
  output logic       sbus_rx_vld,
  output logic       sbus_rx,
  input  wire  [2:0] core_held,
  input  wire        halted,
  input  wire        ndmreset,
  output logic [2:0] core_run,
  output logic       irq_wdt,
  output logic       wdt_rst,
  output logic       sys_rst_n
);

  logic [1:0] por_r;
  logic rst_n_por;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      por_r <= '0;
    end else begin
      por_r <= {por_r[0], 1'b1};
    end
  end
  assign rst_n_por = por_r[1];

  always_ff @(posedge clk or negedge rst_n_por) begin
    if (!rst_n_por) begin
      sys_rst_n <= 1'b0;
    end else begin
      sys_rst_n <= !(ndmreset || wdt_rst);
    end
  end

  sysctl #(
    .NUM_CORES(3),
    .PRE_BITS (PRE_BITS)
  ) u_dut (
    .clk_i    (clk),
    .rst_n    (sys_rst_n),
    .rst_n_por(rst_n_por),
    .rx_vld   (sbus_tx_vld),
    .rx       (sbus_tx),
    .tx_vld   (sbus_rx_vld),
    .tx       (sbus_rx),
    .core_run (core_run),
    .core_held(core_held),
    .halted   (halted),
    .ndmreset (ndmreset),
    .irq_wdt  (irq_wdt),
    .wdt_rst  (wdt_rst)
  );

endmodule

`default_nettype wire

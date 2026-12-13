// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_coremem (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        sbus_tx_vld,
  input  wire        sbus_tx,
  output logic       sbus_rx_vld,
  output logic       sbus_rx,
  input  wire  [2:0] core_held,
  input  wire        hold,
  input  wire  [8:0] dbg_adr,
  output logic       busy,
  output logic [2:0] cm_sel,
  output logic       cm_we
);

  logic [8:0] cm_adr;
  logic [7:0] cm_wdat;
  logic [7:0] cm_rdat[3];
  logic [7:0] mem[1536];

  wire [2:0] p_sel = hold ? 3'b111 : cm_sel;
  wire p_we = hold ? 1'b0 : cm_we;
  wire [8:0] p_adr = hold ? dbg_adr : cm_adr;

  coremem #(
    .NUM_CORES(3),
    .MEMSIZE  (512)
  ) u_dut (
    .clk_i    (clk),
    .rst_n    (rst_n),
    .rx_vld   (sbus_tx_vld),
    .rx       (sbus_tx),
    .tx_vld   (sbus_rx_vld),
    .tx       (sbus_rx),
    .core_held(core_held),
    .hold     (hold),
    .cm_sel   (cm_sel),
    .cm_we    (cm_we),
    .cm_adr   (cm_adr),
    .cm_wdat  (cm_wdat),
    .cm_rdat  (cm_rdat)
  );

  assign busy = u_dut.busy;

  for (genvar k = 0; k < 3; k++) begin : g_core
    always @(posedge clk) begin
      if (p_sel[k] && p_we) begin
        mem[k*512+int'(p_adr)] <= cm_wdat;
      end
      if (p_sel[k]) begin
        cm_rdat[k] <= mem[k*512+int'(p_adr)];
      end
    end
  end

endmodule

`default_nettype wire

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_pin_in #(
  parameter  int unsigned NUM_PINS = 16,
  localparam int unsigned NP       = NUM_PINS,
  localparam int unsigned PB       = $clog2(NP)
) (
  input  logic          clk,
  input  logic          rst_n,
  input  logic [NP-1:0] sync_bypass,
  input  logic [PB-1:0] in_base,
  input  logic [NP-1:0] pin_i_rise,
  input  logic [NP-1:0] pin_i_fall,
  output logic [NP-1:0] rstream,
  output logic [NP-1:0] rrot,
  output logic [NP-1:0] frot
);

  logic [NP-1:0] s_r_q, s_f_q, fstream;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      s_r_q <= '0;
      s_f_q <= '0;
    end else begin
      s_r_q <= pin_i_rise;
      s_f_q <= pin_i_fall;
    end
  end

  assign rstream = (pin_i_rise & sync_bypass) | (s_r_q & ~sync_bypass);
  assign fstream = (pin_i_fall & sync_bypass) | (s_f_q & ~sync_bypass);

  /* verilator lint_off UNUSEDSIGNAL */
  logic [2*NP-1:0] rr, fr;
  /* verilator lint_on UNUSEDSIGNAL */
  assign rr   = {rstream, rstream} >> in_base;
  assign fr   = {fstream, fstream} >> in_base;
  assign rrot = rr[NP-1:0];
  assign frot = fr[NP-1:0];

endmodule

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
/* verilator lint_off DECLFILENAME */

module cjtag_icg (
  input  logic clk,
  input  logic en,
  output logic gclk
);
`ifdef GF180_CELLS
  logic en_l;
  gf180mcu_as_sc_mcu7t3v3__dlxtn_2 u_lat (
    .ENA(clk),
    .D  (en),
    .Q  (en_l)
  );
  gf180mcu_as_sc_mcu7t3v3__and2_2 u_and (
    .A(clk),
    .B(en_l),
    .Y(gclk)
  );
`else
  logic en_l;
  /* verilator lint_off LATCH */
  always_latch if (!clk) en_l = en;
  /* verilator lint_on LATCH */
  assign gclk = clk & en_l;
`endif
endmodule

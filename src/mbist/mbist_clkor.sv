// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_clkor (
  input  logic a,
  input  logic b,
  output logic y
);
`ifdef GF180_CELLS
  gf180mcu_as_sc_mcu7t3v3__or2_2 u_or (
    .A(a),
    .B(b),
    .Y(y)
  );
`else
  assign y = a | b;
`endif
endmodule

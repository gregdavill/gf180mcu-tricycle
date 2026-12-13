// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_rst_sync #(
  parameter int unsigned STAGES = 2
) (
  input  logic clk,
  input  logic arst_n,
  output logic rst_n
);
  /* verilator lint_off SYNCASYNCNET */
  logic [STAGES-1:0] s;
  /* verilator lint_on SYNCASYNCNET */
  always_ff @(posedge clk or negedge arst_n)
    if (!arst_n) s <= '0;
    else s <= {s[STAGES-2:0], 1'b1};
  assign rst_n = s[STAGES-1];
endmodule

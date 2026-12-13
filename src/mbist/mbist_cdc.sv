// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
/* verilator lint_off DECLFILENAME */

module mbist_sync #(
  parameter int unsigned STAGES    = 2,
  parameter logic        RESET_VAL = 1'b0
) (
  input  logic clk,
  input  logic rst_n,
  input  logic d,
  output logic q
);
  logic [STAGES-1:0] s;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) s <= {STAGES{RESET_VAL}};
    else        s <= {s[STAGES-2:0], d};
  assign q = s[STAGES-1];
endmodule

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
    else         s <= {s[STAGES-2:0], 1'b1};
  assign rst_n = s[STAGES-1];
endmodule

module mbist_req_sync (
  input  logic clk,
  input  logic rst_n,
  input  logic req_tgl,
  input  logic accept,
  input  logic discard,
  output logic pulse,
  output logic ack_tgl
);
  logic req_s;
  mbist_sync u_s (.clk(clk), .rst_n(rst_n), .d(req_tgl), .q(req_s));

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n)                  ack_tgl <= 1'b0;
    else if (accept || discard)  ack_tgl <= req_s;

  assign pulse = (req_s ^ ack_tgl) & accept & ~discard;
endmodule

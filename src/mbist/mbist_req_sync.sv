// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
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
  mbist_sync u_s (
    .clk  (clk),
    .rst_n(rst_n),
    .d    (req_tgl),
    .q    (req_s)
  );

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ack_tgl <= 1'b0;
    end else if (accept || discard) begin
      ack_tgl <= req_s;
    end
  end

  assign pulse = (req_s ^ ack_tgl) & accept & ~discard;
endmodule

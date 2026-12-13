// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_clkmux (
  input  logic clk_a,
  input  logic rst_a_n,
  input  logic ce_a,
  input  logic clk_b,
  input  logic rst_b_n,
  input  logic ce_b,
  input  logic sel,
  output logic clk_o,
  output logic a_on,
  output logic b_on
);

  logic a_s1, a_s2, b_s1, b_s2, ga, gb;

  always_ff @(posedge clk_a or negedge rst_a_n) begin
    if (!rst_a_n) begin
      a_s1 <= 1'b0;
      a_s2 <= 1'b0;
    end else begin
      a_s1 <= ~sel & ~b_on;
      a_s2 <= a_s1;
    end
  end

  always_ff @(negedge clk_a or negedge rst_a_n) begin
    if (!rst_a_n) begin
      a_on <= 1'b0;
    end else begin
      a_on <= a_s2;
    end
  end

  always_ff @(posedge clk_b or negedge rst_b_n) begin
    if (!rst_b_n) begin
      b_s1 <= 1'b0;
      b_s2 <= 1'b0;
    end else begin
      b_s1 <= sel & ~a_on;
      b_s2 <= b_s1;
    end
  end

  always_ff @(negedge clk_b or negedge rst_b_n) begin
    if (!rst_b_n) begin
      b_on <= 1'b0;
    end else begin
      b_on <= b_s2;
    end
  end

  mbist_icg u_ga (
    .clk (clk_a),
    .en  (a_s2 & ce_a),
    .te  (1'b0),
    .gclk(ga)
  );
  mbist_icg u_gb (
    .clk (clk_b),
    .en  (b_s2 & ce_b),
    .te  (1'b0),
    .gclk(gb)
  );
  mbist_clkor u_or (
    .a(ga),
    .b(gb),
    .y(clk_o)
  );

endmodule

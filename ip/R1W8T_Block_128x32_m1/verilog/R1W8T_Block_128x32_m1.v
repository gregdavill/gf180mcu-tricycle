(* blackbox *)
module R1W8T_Block_128x32_m1(
`ifdef USE_POWER_PINS
  vdd, vss,
`endif
  a1, d1, we1, ce1, clk1, q1, a2, ce2, clk2, q2);
`ifdef USE_POWER_PINS
  inout wire vdd;  // power pins of the powered (gate level) netlist
  inout wire vss;
`endif
  // 1R1W SRAM: port 1 read/write, port 2 read only.
  input wire [6:0] a1;
  input wire [31:0] d1;
  input wire [3:0] we1;
  input wire ce1;
  input wire clk1;
  output wire [31:0] q1;
  input wire [6:0] a2;
  input wire ce2;
  input wire clk2;
  output reg [31:0] q2;

  reg [31:0] mem [0:127];
  reg [6:0] a1_latch;

  // Clock enables: ce1/ce2 are sampled on the rising edge of
  // clk1/clk2 like the address. With ce = 0 the clock of the port is
  // gated inside the macro: the cycle does nothing and q1/q2 hold.

  // Port 1: a1, d1 and we1 are sampled on the rising edge of clk1;
  // writes go to the address presented on that edge and q1 shows
  // mem[a1_latch] (valid before the next rising edge).
  always @(posedge clk1) if (ce1) begin
    a1_latch <= a1;
    if (we1[0]) begin
      mem[a1][7:0] <= d1[7:0];
    end
    if (we1[1]) begin
      mem[a1][15:8] <= d1[15:8];
    end
    if (we1[2]) begin
      mem[a1][23:16] <= d1[23:16];
    end
    if (we1[3]) begin
      mem[a1][31:24] <= d1[31:24];
    end
  end

  assign q1 = mem[a1_latch];

  // Port 2: a2 is sampled on the rising edge of clk2 (clk2 high:
  // evaluate, low: precharge); the read data is captured during the
  // high phase of the same cycle, self-timed by a replica read bit
  // line (at the latest at the falling edge of clk2): q2 changes after
  // the rising edge of the read cycle (clk2 -> q2 delay, shorter than
  // the minimum clk2 high time) and holds until the next read. The
  // model registers q2 on the rising edge.
  // Read during write: a port 2 read of the word port 1 writes in the
  // same cycle (overlapping clock high phases) is undefined; this model
  // returns the old data. The circuit gives either the bitwise AND of old
  // and new data (a 0 stored early in the evaluate phase discharges the
  // single ended read bit line) or the new data: it depends on timing.
  always @(posedge clk2) begin
    if (ce2) q2 <= mem[a2];
  end
endmodule

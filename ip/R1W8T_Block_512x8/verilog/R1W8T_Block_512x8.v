(* blackbox *)
module R1W8T_Block_512x8(
`ifdef USE_POWER_PINS
  vdd, vss,
`endif
  a1, d1, we1, ce1, clk1, q1, a2, ce2, clk2, q2);
`ifdef USE_POWER_PINS
  inout wire vdd;  // power pins of the powered (gate level) netlist
  inout wire vss;
`endif
  // 1R1W SRAM: port 1 read/write, port 2 read only.
  input wire [8:0] a1;
  input wire [7:0] d1;
  input wire [0:0] we1;
  input wire ce1;
  input wire clk1;
  output wire [7:0] q1;
  input wire [8:0] a2;
  input wire ce2;
  input wire clk2;
  output reg [7:0] q2;

  reg [7:0] mem [0:511];
  reg [8:0] a1_latch;
  reg [8:0] a2_latch;
  reg ce2_latch;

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
  end

  assign q1 = mem[a1_latch];

  // Port 2: a2 is sampled on the rising edge of clk2 (clk2 high:
  // evaluate, low: precharge); the read data is registered on the
  // falling edge of clk2 and holds for a full cycle.
  // Read during write: a port 2 read of the word port 1 writes in the
  // same cycle (overlapping clock high phases) is undefined; this model
  // returns the new data. The circuit gives either the bitwise AND of old
  // and new data (a 0 stored early in the evaluate phase discharges the
  // single ended read bit line) or the new data: it depends on timing.
  always @(posedge clk2) begin
    ce2_latch <= ce2;
    if (ce2) a2_latch <= a2;
  end

  always @(negedge clk2) begin
    if (ce2_latch) q2 <= mem[a2_latch];
  end
endmodule

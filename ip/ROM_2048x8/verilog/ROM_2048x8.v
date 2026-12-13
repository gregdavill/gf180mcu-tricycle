// ROM_2048x8: via1 programmed NOR ROM, 2048 x 8 bits
module ROM_2048x8(
`ifdef USE_POWER_PINS
  vdd, vss,
`endif
  a, ce, clk, q);
`ifdef USE_POWER_PINS
  inout wire vdd;  // power pins of the powered (gate level) netlist
  inout wire vss;
`endif
  input wire [10:0] a;
  input wire ce;
  input wire clk;
  output reg [7:0] q;

  reg [7:0] mem [0:2047];

  // contents: loaded at simulation time with $readmemh (one hex word per line, lowest
  // address first; rom_patch.py writes it normalised): the file in the parameter MEMFILE,
  // or the one given on the simulator command line as +ROM_2048x8_hex=<file>
  parameter MEMFILE = "ROM_2048x8.hex";
  reg [8*1024-1:0] memfile;
  initial begin
    memfile = MEMFILE;
    if ($value$plusargs("ROM_2048x8_hex=%s", memfile)) begin end
    $readmemh(memfile, mem);
  end

// a is sampled on the rising edge of clk (clk high: evaluate, low:
// precharge); the read data is captured during the high phase of
// the same cycle, self-timed by a replica read bit line (at the
// latest at the falling edge of clk): q changes after the rising
// edge of the read cycle (clk -> q delay, shorter than the minimum
// clk high time) and holds until the next read. The model
// registers q on the rising edge.
// ce is sampled like a; with ce = 0 the clock is gated inside the
// macro: no read, q holds.
  // q is undefined until the first read.
  always @(posedge clk) begin
    if (ce) q <= mem[a];
  end
endmodule

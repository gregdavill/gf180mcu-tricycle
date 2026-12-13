// Blackbox for the c4m-flexmem via1 mask ROM (2048 words x 8 bits)
// ce at a rising clk edge reads a; q changes after that edge (self-timed
// capture in the clk high phase) and holds until the next read.

(* blackbox *)
module ROM_2048x8 #(
    parameter MEMFILE = ""  // simulation image (model only; rom_block sets it)
) (
`ifdef USE_POWER_PINS
    inout wire vdd,
    inout wire vss,
`endif
    input  wire [10:0] a,
    input  wire       ce,
    input  wire       clk,
    output wire [7:0] q
);
endmodule

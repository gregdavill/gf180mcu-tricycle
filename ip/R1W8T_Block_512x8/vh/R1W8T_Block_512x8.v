// Blackbox for the c4m-flexmem 1R1W SRAM (512 words x 8 bits)
// Port 1: read/write on clk1, port 2: read only on clk2. ce1/ce2 gate the
// port clocks inside the macro (a cycle with ce = 0 does nothing).

(* blackbox *)
module R1W8T_Block_512x8 (
`ifdef USE_POWER_PINS
    inout wire vdd,
    inout wire vss,
`endif
    input  wire [8:0] a1,
    input  wire [7:0] d1,
    input  wire [0:0] we1,
    input  wire       ce1,
    input  wire       clk1,
    output wire [7:0] q1,
    input  wire [8:0] a2,
    input  wire       ce2,
    input  wire       clk2,
    output wire [7:0] q2
);
endmodule

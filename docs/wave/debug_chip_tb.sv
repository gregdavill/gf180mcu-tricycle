`timescale 1ns/1ps

module io_cell #(
    parameter bit DDR_OUT = 1'b1,
    parameter bit DDR_IN  = 1'b1
) (
    input  wire clk,
    input  wire rst_n,
    input  wire o_rise,
    input  wire o_fall,
    input  wire oe,
    output reg  i_rise,
    output reg  i_fall,
    output reg  pad_a,
    output reg  pad_oe,
    input  wire pad_y
);
  always @(posedge clk or negedge rst_n)
    if (!rst_n) pad_oe <= 1'b0;
    else        pad_oe <= oe;
  always @(posedge clk) begin
    pad_a  <= o_rise;
    i_rise <= pad_y;
    i_fall <= pad_y;
  end
endmodule

module debug_chip_tb;
  localparam int N = 54;
  logic clk = 0, rst_n = 1;
  logic [N-1:0] bin, bout, boe;

  chip_core #(.NUM_BIDIR_PADS(N)) u (
    .clk, .rst_n,
    .bidir_in (bin), .bidir_out (bout), .bidir_oe (boe),
    .bidir_cs (), .bidir_sl (), .bidir_ie (), .bidir_pu (), .bidir_pd ()
  );

  logic tckc = 0, host_v = 1, host_oe = 1;
  wire  tmsc = boe[53] ? bout[53] : host_oe ? host_v : 1'b1;
  always_comb begin
    bin = '1;
    bin[52] = tckc;
    bin[53] = tmsc;
  end

  initial begin #10 clk = 1; forever #10 clk = ~clk; end

  task automatic cyc(input logic v, input logic drive = 1'b1);
    host_v = v; host_oe = drive; #50; tckc = 1; #50; tckc = 0;
  endtask

  task automatic escape(input int edges);
    host_v = 0; host_oe = 1; #50; tckc = 1;
    repeat (edges) begin #50; host_v = !host_v; end
    #50; tckc = 0;
  endtask

  task automatic bit_(input logic m, input logic d);
    cyc(!d); cyc(m); cyc(1'b0, 1'b0);
  endtask

  task automatic shift_ir(input logic [4:0] v);
    bit_(1, 0); bit_(1, 0); bit_(0, 0); bit_(0, 0);
    for (int i = 0; i < 5; i++) bit_(i == 4, v[i]);
    bit_(1, 0); bit_(0, 0);
  endtask

  task automatic shift_dr(input logic [40:0] v, input int len);
    bit_(1, 0); bit_(0, 0); bit_(0, 0);
    for (int i = 0; i < len; i++) bit_(i == len - 1, v[i]);
    bit_(1, 0); bit_(0, 0);
  endtask

  localparam logic [11:0] ACT_OSCAN1 = 12'b0000_1000_1100;

  initial begin
    $dumpfile(`VCD);
    $dumpvars(1, debug_chip_tb);
    $dumpvars(1, u);
    $dumpvars(0, u.u_cjtag);
    $dumpvars(1, u.u_jtag_tap);
    $dumpvars(1, u.u_dbg_dtm);
    $dumpvars(1, u.u_dbg_dm);
    $dumpvars(1, u.gen_proc_wrapper[0].u_proc_wrapper.u_proc.servile.dbg);
    #5 rst_n = 0;
    #95 rst_n = 1;
    #20000;
    escape(8);
    repeat (3) cyc(0);
    escape(6);
    for (int i = 0; i < 12; i++) cyc(ACT_OSCAN1[i]);
    repeat (6) bit_(1, 0);
    bit_(0, 0);
    shift_ir(5'h11);
    shift_dr({7'h10, 32'h0000_0001, 2'd2}, 41);
    repeat (4) bit_(0, 0);
    shift_dr({7'h10, 32'h8000_0001, 2'd2}, 41);
    repeat (60) bit_(0, 0);
    $finish;
  end
endmodule

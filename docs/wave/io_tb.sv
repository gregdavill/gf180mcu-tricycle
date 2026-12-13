`timescale 1ns/1ps
module io_tb;
  logic clk = 0, rst_n = 0, o_rise = 0, o_fall = 0, oe = 0, pad_y = 0;
  wire  i_rise, i_fall, pad_a, pad_oe;

  io_cell u (.clk, .rst_n, .o_rise, .o_fall, .oe, .i_rise, .i_fall, .pad_a, .pad_oe, .pad_y);

  initial forever begin #10 clk = 1; #10 clk = 0; end

  task automatic cyc(input logic r, input logic f, input logic e);
    @(posedge clk); #2 o_rise = r; o_fall = f; oe = e;
  endtask

  logic [31:0] ypat = 32'b0110_1001_1100_0011_0101_1010_0110_0000;
  initial begin
    #15;
    for (int i = 0; i < 32; i++) begin pad_y = ypat[i]; #10; end
  end

  initial begin
    $dumpfile(`VCD);
    $dumpvars(1, io_tb);
    $dumpvars(1, u);
    #50 rst_n = 1;
    cyc(0, 0, 1);
    cyc(1, 1, 1); cyc(1, 1, 1); cyc(0, 0, 1);
    cyc(1, 0, 1); cyc(1, 0, 1); cyc(1, 0, 1);
    cyc(0, 1, 1); cyc(0, 0, 1); cyc(0, 0, 0);
    repeat (3) @(posedge clk);
    $finish;
  end
endmodule

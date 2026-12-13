`timescale 1ns / 1ps
`default_nettype none

module mailbox_tb;
  localparam int N = 3;

  logic clk = 0, rst_n = 0;
  always begin
    #5 clk = ~clk;
  end

  wire rx_vld, rx, tx_vld, tx;
  sbus_drv u_drv (
    .clk   (clk),
    .rx_vld(rx_vld),
    .rx    (rx),
    .tx_vld(tx_vld),
    .tx    (tx)
  );

  wire [N-1:0] irq;
  logic dbg = 1'b0;
  mailbox #(
    .NUM_CORES(N)
  ) dut (
    .clk_i (clk),
    .rst_n (rst_n),
    .rx_vld(rx_vld),
    .rx    (rx),
    .tx_vld(tx_vld),
    .tx    (tx),
    .dbg   (dbg),
    .irq_o (irq)
  );

  localparam logic [11:0] PEND = 12'h40, SET = 12'h44, CLR = 12'h48;

  task automatic wr(input logic [11:0] a, input logic [31:0] d, input logic [3:0] s = 4'hf);
    u_drv.wr(24'(a), d, s);
  endtask

  task automatic rd(input logic [11:0] a, output logic [31:0] r);
    u_drv.rd(24'(a), r);
  endtask

  int errors = 0;
  task automatic check(input string what, input logic [31:0] got, input logic [31:0] exp);
    if (got !== exp) begin
      errors++;
      $display("ERROR %0t: %s = %h, expected %h", $time, what, got, exp);
    end
  endtask

  initial begin
    logic [31:0] r;
    repeat (3) @(posedge clk);
    rst_n = 1;

    for (int n = 0; n < N; n++) begin
      rd(12'(4 * n), r);
      check("MSG reset", r, 0);
    end
    rd(PEND, r);
    check("PEND reset", r, 0);
    for (int n = 0; n < N; n++) begin
      wr(12'(4 * n), 32'h1111_1111 * (n + 1));
    end
    for (int n = 0; n < N; n++) begin
      rd(12'(4 * n), r);
      check("MSG", r, 32'h1111_1111 * (n + 1));
    end
    wr(12'h4, 32'hAABB_CCDD, 4'b0101);
    rd(12'h4, r);
    check("MSG byte selects", r, 32'h22BB_22DD);
    rd(12'(4 * N), r);
    check("no MSG[N]", r, 0);

    wr(SET, 32'h5);
    rd(PEND, r);
    check("PEND set", r, 5);
    check("irq", irq, 3'b101);
    wr(SET, 32'hFFFF_FFF2);
    rd(PEND, r);
    check("PEND set more", r, 7);
    wr(CLR, 32'h1);
    rd(PEND, r);
    check("PEND clear", r, 6);
    check("irq after clear", irq, 3'b110);
    wr(PEND, 32'h0);
    rd(PEND, r);
    check("PEND is read only", r, 6);
    rd(SET, r);
    check("SET reads 0", r, 0);
    wr(CLR, 32'h6);
    check("all clear", irq, 0);

    dbg = 1'b1;
    rd(12'h80, r);
    check("SEM0 debugger read", r, 0);
    rd(12'h80, r);
    check("SEM0 debugger read: not taken", r, 0);
    dbg = 1'b0;
    rd(12'h80, r);
    check("SEM0 taken", r, 0);
    dbg = 1'b1;
    rd(12'h80, r);
    check("SEM0 debugger read: taken", r, 1);
    dbg = 1'b0;
    rd(12'h80, r);
    check("SEM0 busy", r, 1);
    rd(12'h84, r);
    check("SEM1 independent", r, 0);
    wr(12'h80, 0);
    rd(12'h80, r);
    check("SEM0 after release", r, 0);
    rd(12'h80, r);
    check("SEM0 busy again", r, 1);
    wr(12'h9C, 1);
    rd(12'h9C, r);
    check("SEM7 set by a write", r, 1);
    check("SEM state", dut.sem, 8'h83);

    if (errors == 0) begin
      $display("PASS");
    end else begin
      $display("FAIL: %0d errors", errors);
    end
    $finish;
  end

  initial begin
    #1ms;
    $display("FAIL: timeout");
    $finish;
  end
endmodule

`default_nettype wire

`timescale 1ns / 1ps
`default_nettype none

module uart_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    wire  txd, irq_rx, irq_tx, rxv, txe;
    logic rxd = 1'b1;

    uart dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .txd, .rxd, .irq_rx, .irq_tx, .rxv, .txe, .dbg(1'b0)
    );

    wire txbusy = dut.tx_run || !dut.txe;

    localparam logic [23:0] DATA = 24'h0, STAT = 24'h4, CTRL = 24'h8, DIV = 24'hC;

    logic [31:0] r;

    task automatic send(input logic [7:0] b, input int n);
        logic [9:0] f;
        f = {1'b1, b, 1'b0};
        @(negedge clk);
        for (int i = 0; i < 10; i++) begin
            rxd = f[i];
            repeat (n) @(negedge clk);
        end
        rxd = 1'b1;
        repeat (4) @(posedge clk);
    endtask

    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, uart_tb);
        repeat (3) @(posedge clk);
        rst_n = 1;
        u_drv.wr(DIV, 32'h0040);
        send(8'h00, 4);
        u_drv.rd(DATA, r);
        u_drv.wr(DIV, 32'h0028);
        u_drv.wr(DATA, 32'h35);
        wait (!dut.tx_run);
        repeat (10) @(posedge clk);
        u_drv.wr(DIV, 32'h0020);
        u_drv.wr(CTRL, 32'h2);
        repeat (5) @(posedge clk);
        send(8'hA6, 2);
        u_drv.rd(DATA, r);
        repeat (10) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

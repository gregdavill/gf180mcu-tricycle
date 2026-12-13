`timescale 1ns / 1ps
`default_nettype none

module mailbox_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    logic rx_vld = 0, rx = 0;
    wire  tx_vld, tx;
    wire [2:0] irq;

    mailbox #(.NUM_CORES(3)) dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .irq_o(irq), .dbg(1'b0)
    );

    wire sem0 = dut.sem[0];

    task automatic access(input bit w, input logic [11:0] a, input logic [3:0] s,
                          input logic [31:0] dat, output logic [31:0] r);
        logic [14:0] hdr;
        hdr = {a[11:2], s, w};
        for (int i = 0; i < 15 + (w ? 32 : 0); i++) begin
            rx_vld <= 1'b1;
            rx     <= i < 15 ? hdr[i] : dat[i-15];
            @(posedge clk);
        end
        rx_vld <= 1'b0;
        rx     <= 1'b0;
        r = 0;
        @(posedge clk);
        while (!tx_vld) @(posedge clk);
        for (int i = 0; tx_vld; i++) begin
            if (i < 32) r[i] = tx;
            @(posedge clk);
        end
    endtask

    logic [31:0] r;
    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, mailbox_tb);
        repeat (2) @(posedge clk);
        rst_n <= 1;
        repeat (2) @(posedge clk);
        access(1, 12'h004, 4'hF, 32'h8000_0100, r);
        repeat (2) @(posedge clk);
        access(1, 12'h044, 4'hF, 32'h2, r);
        repeat (6) @(posedge clk);
        access(1, 12'h048, 4'hF, 32'h2, r);
        repeat (2) @(posedge clk);
        access(0, 12'h080, 4'hF, 32'h0, r);
        if (r !== 0) $display("ERROR: SEM[0] %h", r);
        repeat (2) @(posedge clk);
        access(0, 12'h080, 4'hF, 32'h0, r);
        if (r !== 1) $display("ERROR: SEM[0] %h", r);
        repeat (2) @(posedge clk);
        access(1, 12'h080, 4'hF, 32'h0, r);
        repeat (4) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

`timescale 1ns / 1ps
`default_nettype none

module gram_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    logic rx_vld = 0, rx = 0;
    wire  tx_vld, tx, wso;

    gram #(.INST_ID(10)) dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .wrck(1'b0), .wrstn(1'b0), .select_wir(1'b0), .capture_wr(1'b0),
        .shift_wr(1'b0), .update_wr(1'b0), .wsi(1'b0), .wso
    );

    wire [ 3:0] ce = {dut.g_mem[3].ce, dut.g_mem[2].ce, dut.g_mem[1].ce, dut.g_mem[0].ce};
    wire [31:0] q1 = {dut.q1[3], dut.q1[2], dut.q1[1], dut.q1[0]};
    wire [ 8:0] a1 = dut.adr_i[10:2];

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
        $dumpvars(0, gram_tb);
        repeat (2) @(posedge clk);
        rst_n <= 1;
        repeat (2) @(posedge clk);
        access(1, 12'h00C, 4'hF, 32'h5566_7788, r);
        repeat (2) @(posedge clk);
        access(1, 12'h010, 4'hF, 32'h1122_3344, r);
        repeat (2) @(posedge clk);
        access(1, 12'h010, 4'b0100, 32'h00A5_0000, r);
        repeat (2) @(posedge clk);
        access(0, 12'h00C, 4'hF, 32'h0, r);
        if (r !== 32'h5566_7788) $display("ERROR: read %h", r);
        access(0, 12'h010, 4'hF, 32'h0, r);
        if (r !== 32'h11A5_3344) $display("ERROR: read %h", r);
        repeat (4) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

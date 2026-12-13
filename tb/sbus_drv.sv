`timescale 1ns / 1ps
`default_nettype none

module sbus_drv #(
    parameter int AW = 10
) (
    input  wire  clk,
    output logic rx_vld,
    output logic rx,
    input  wire  tx_vld,
    input  wire  tx
);
    initial begin
        rx_vld = 1'b0;
        rx     = 1'b0;
    end

    task automatic access(input bit w, input logic [23:0] a, input logic [3:0] s,
                          input logic [31:0] dat, output logic [31:0] r);
        logic [AW+4:0] hdr;
        hdr = {a[AW+1:2], s, w};
        @(negedge clk);
        for (int i = 0; i < AW + 5; i++) begin
            rx_vld = 1'b1;
            rx     = hdr[i];
            @(negedge clk);
        end
        if (w) begin
            for (int i = 0; i < 32; i++) begin
                rx_vld = 1'b1;
                rx     = dat[i];
                @(negedge clk);
            end
        end
        rx_vld = 1'b0;
        rx     = 1'b0;
        r      = 0;
        while (!tx_vld) @(negedge clk);
        for (int i = 0; tx_vld; i++) begin
            if (i < 32) r[i] = tx;
            @(negedge clk);
        end
    endtask

    task automatic wr(input logic [23:0] a, input logic [31:0] dat, input logic [3:0] s = 4'hf);
        logic [31:0] r;
        access(1'b1, a, s, dat, r);
    endtask

    task automatic rd(input logic [23:0] a, output logic [31:0] r);
        access(1'b0, a, 4'hf, 32'd0, r);
    endtask
endmodule

`default_nettype wire

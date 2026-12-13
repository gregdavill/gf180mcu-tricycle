`timescale 1ns / 1ps
`default_nettype none

module spi_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    wire  sck, mosi, cs_n, irq, busy;
    logic miso_pin = 1'b0;
    logic miso_q;

    spi dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .sck, .mosi, .cs_n, .miso(miso_q), .irq, .busy
    );

    wire capture = dut.cap_d[1];

    logic sck_pin, mosi_pin, cs_pin;
    always_ff @(posedge clk) begin
        sck_pin  <= sck;
        mosi_pin <= mosi;
        cs_pin   <= cs_n;
        miso_q   <= miso_pin;
    end

    localparam real TV = 8.0;
    logic       s_cpol = 0, s_cpha = 0;
    logic [7:0] s_tx = 8'h3C, s_sh, s_rx;

    always @(negedge cs_pin) begin
        s_sh = s_tx;
        if (!s_cpha) miso_pin <= #(TV) s_sh[7];
    end
    always @(sck_pin) begin
        if (cs_pin === 1'b0 && $time > 0) begin
            if ((sck_pin != s_cpol) == !s_cpha) begin
                s_rx = {s_rx[6:0], mosi_pin};
            end else if (s_cpha) begin
                miso_pin <= #(TV) s_sh[7];
                s_sh = {s_sh[6:0], 1'b0};
            end else begin
                s_sh = {s_sh[6:0], 1'b0};
                miso_pin <= #(TV) s_sh[7];
            end
        end
    end

    localparam logic [23:0] DATA = 24'h0, STAT = 24'h4, CTRL = 24'h8, DIV = 24'hC;

    logic [31:0] r;

    task automatic xfer(input logic cpol, input logic cpha);
        u_drv.wr(CTRL, {28'd0, 2'b10, cpha, cpol});
        s_cpol = cpol;
        s_cpha = cpha;
        repeat (4) @(posedge clk);
        u_drv.wr(DATA, 32'hA5);
        wait (!busy);
        repeat (6) @(posedge clk);
    endtask

    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, spi_tb);
        repeat (3) @(posedge clk);
        rst_n = 1;
        u_drv.wr(DIV, 32'h00);
        xfer(0, 0);
        u_drv.wr(DIV, 32'h01);
        xfer(0, 0);
        u_drv.wr(DIV, 32'h00);
        xfer(0, 0);
        xfer(0, 1);
        xfer(1, 0);
        xfer(1, 1);
        u_drv.rd(DATA, r);
        if (r[7:0] !== 8'h3C || s_rx !== 8'hA5) $display("ERROR: %h %h", r[7:0], s_rx);
        repeat (4) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

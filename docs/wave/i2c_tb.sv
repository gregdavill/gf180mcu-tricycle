`timescale 1ns / 1ps
`default_nettype none

module i2c_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    wire  scl_oe, sda_oe, irq, busy;
    logic scl_q = 1'b1, sda_q = 1'b1;

    i2c dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .scl_oe, .sda_oe, .scl_i(scl_q), .sda_i(sda_q), .irq, .busy
    );

    logic m_scl = 1'b0, m_sda = 1'b0;
    logic s_scl = 1'b0, s_sda = 1'b0;
    always_ff @(posedge clk) begin
        m_scl <= scl_oe;
        m_sda <= sda_oe;
    end
    wire scl = !(m_scl || s_scl);
    wire sda = !(m_sda || s_sda);
    always_ff @(posedge clk) begin
        scl_q <= scl;
        sda_q <= sda;
    end

    logic ack = 1'b1, stretch = 1'b0, active = 1'b0;
    int   cnt = 0;

    always @(negedge sda) if (scl) begin
        active = 1'b1;
        cnt = -1;
    end
    always @(posedge sda) if (scl) active = 1'b0;
    always @(negedge scl) if (active) begin
        cnt++;
        if (cnt == 9) begin
            s_sda <= #20 1'b0;
            cnt = 0;
            if (stretch) s_scl = 1'b1;
        end else if (cnt == 8) begin
            if (ack) s_sda <= #20 1'b1;
        end
    end

    localparam logic [23:0] CMD = 24'h0, STAT = 24'h4, CTRL = 24'h8, DIV = 24'hC;

    task automatic cmd(input logic [12:0] c);
        u_drv.wr(CMD, 32'(c));
        while (busy) @(posedge clk);
        repeat (10) @(posedge clk);
    endtask

    logic [31:0] r;

    initial begin
        #200000 $display("TIMEOUT"); $finish;
    end

    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, i2c_tb);
        repeat (3) @(posedge clk);
        rst_n = 1;
        u_drv.wr(DIV, 32'h01);
        stretch = 1'b1;
        cmd(13'h03A0);
        stretch = 1'b0;
        fork
            cmd(13'h0212);
            begin
                @(posedge busy);
                repeat (5) @(posedge clk);
                s_scl = 1'b0;
            end
        join
        cmd(13'h03A0);
        ack = 1'b0;
        cmd(13'h0A34);
        u_drv.rd(STAT, r);
        if (r[4:0] !== 5'b01010) $display("ERROR: STAT %h", r);
        repeat (4) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

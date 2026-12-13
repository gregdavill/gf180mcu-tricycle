`timescale 1ns / 1ps
`default_nettype none

module uart_tb;
    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    wire txd, irq_rx, irq_tx;
    logic rxd_m = 1'b1, loop = 1'b0;
    wire rxd = loop ? txd : rxd_m;

    logic dbg = 1'b0;
    uart dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx, .dbg,
        .txd, .rxd, .irq_rx, .irq_tx
    );

    localparam logic [11:0] DATA = 12'h0, STAT = 12'h4, CTRL = 12'h8, DIV = 12'hC;

    task automatic wr(input logic [11:0] a, input logic [31:0] d);
        u_drv.wr(24'(a), d);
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

    task automatic send_rx(input logic [7:0] b, input real bit_clks, input logic stop = 1'b1);
        logic [9:0] f;
        f = {stop, b, 1'b0};
        for (int i = 0; i < 10; i++) begin
            rxd_m = f[i];
            #(bit_clks * 10.0);
        end
        rxd_m = 1'b1;
    endtask

    logic [31:0] r;
    logic [7:0]  b;
    real         bitlen;

    task automatic sample_tx(input real bit_clks, output logic [7:0] v, output logic stop);
        @(negedge txd);
        #(bit_clks * 10.0 * 1.5);
        for (int i = 0; i < 8; i++) begin
            v[i] = txd;
            #(bit_clks * 10.0);
        end
        stop = txd;
    endtask

    initial begin
        logic st;
        repeat (3) @(posedge clk);
        rst_n = 1;
        repeat (3) @(posedge clk);

        rd(DIV, r);  check("DIV reset", r, 32'h1B20);
        rd(STAT, r); check("STAT reset", r, 32'h1);
        rd(CTRL, r); check("CTRL reset", r, 0);
        check("txd idle", txd, 1);
        check("irqs off", {irq_rx, irq_tx}, 0);

        wr(DIV, 32'h149);
        rd(DIV, r); check("DIV", r, 32'h149);
        bitlen = 20.5625;

        fork
            sample_tx(bitlen, b, st);
            wr(DATA, 32'hA5);
        join
        check("TX byte", b, 8'hA5);
        check("TX stop", st, 1);
        wait (!dut.tx_run);
        rd(STAT, r); check("STAT idle", r, 32'h1);

        begin
            int t0, t1, n;
            n = 0;
            fork
                begin
                    for (int k = 0; k < 16; k++) begin
                        do rd(STAT, r); while (!r[0]);
                        wr(DATA, 32'h00);
                    end
                end
                begin
                    @(negedge txd);
                    t0 = $time;
                    repeat (15) @(negedge txd);
                    t1 = $time;
                end
            join
            if ((t1 - t0) / 10.0 / 150.0 < bitlen - 0.1 || (t1 - t0) / 10.0 / 150.0 > bitlen + 0.1) begin
                errors++;
                $display("ERROR: average bit %f clks, expected %f", (t1 - t0) / 10.0 / 150.0, bitlen);
            end else begin
                $display("average bit %f clks (DIV %f)", (t1 - t0) / 10.0 / 150.0, bitlen);
            end
        end
        wait (!dut.tx_run);

        fork
            begin
                sample_tx(bitlen, b, st); check("held 1", b, 8'h11);
                sample_tx(bitlen, b, st); check("held 2", b, 8'h22);
            end
            begin
                wr(DATA, 32'h11);
                rd(STAT, r); check("TXE after first", r[1:0], 2'b11);
                wr(DATA, 32'h22);
                rd(STAT, r); check("full", r[1:0], 2'b10);
                wr(DATA, 32'h33);
            end
        join
        #(bitlen * 10.0 * 2);
        check("third dropped (txd idle)", dut.tx_run, 0);

        send_rx(8'h5A, bitlen * 0.98);
        repeat (5) @(posedge clk);
        rd(STAT, r); check("RXV", r[3:2], 2'b01);
        dbg = 1'b1;
        rd(DATA, r); check("RX byte, debugger read", r, 32'h5A);
        rd(STAT, r); check("RXV kept by a debugger read", r[3:2], 2'b01);
        dbg = 1'b0;
        rd(DATA, r); check("RX byte", r, 32'h5A);
        rd(STAT, r); check("RXV cleared by the read", r[3:2], 2'b00);

        send_rx(8'hC3, bitlen * 1.02);
        send_rx(8'h3C, bitlen);
        repeat (5) @(posedge clk);
        rd(STAT, r); check("OVR", r[3:2], 2'b11);
        rd(DATA, r); check("first kept", r, 32'hC3);
        wr(STAT, 32'h8);
        rd(STAT, r); check("OVR cleared", r[3:2], 2'b00);

        rxd_m = 0; #(bitlen * 10.0 * 0.3); rxd_m = 1;
        #(bitlen * 10.0 * 12);
        send_rx(8'h77, bitlen, 1'b0);
        #(bitlen * 10.0 * 2);
        rd(STAT, r); check("glitch / bad stop: nothing", r[3:2], 2'b00);

        loop = 1;
        wr(CTRL, 32'h3);
        check("TX irq (TXE)", irq_tx, 1);
        check("no RX irq", irq_rx, 0);
        for (int k = 0; k < 4; k++) begin
            wr(DATA, 32'(8'h40 + k * 8'h11));
            wait (irq_rx);
            rd(DATA, r); check("loopback", r, 32'(8'h40 + k * 8'h11));
        end
        check("RX irq cleared", irq_rx, 0);
        wr(CTRL, 32'h0);
        check("TX irq off", irq_tx, 0);

        if (errors == 0) $display("PASS");
        else $display("FAIL: %0d errors", errors);
        $finish;
    end

    initial begin
        #50ms;
        $display("FAIL: timeout");
        $finish;
    end
endmodule

`default_nettype wire

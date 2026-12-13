`timescale 1ns / 1ps
`default_nettype none

module timer_tb;
    localparam int W = 16, CH = 4;

    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    logic [7:0] tin = 0;
    wire        irq_time;
    wire  [7:0] tout;

    timer #(
        .W  (W),
        .CH (CH),
        .NIN(8)
    ) dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .timer_out(tout), .timer_in(tin),
        .irq_o(), .irq_time(irq_time)
    );

    task automatic wr(input logic [11:0] a, input logic [31:0] d);
        u_drv.wr(24'(a), d);
    endtask

    task automatic rd(input logic [11:0] a, output logic [31:0] r);
        u_drv.rd(24'(a), r);
    endtask

    localparam logic [11:0] CTRL = 12'h00, STATUS = 12'h04, PRESCALE = 12'h08;
    localparam logic [11:0] TIME = 12'h80, TIMECMP = 12'h84;
    function automatic logic [11:0] CFG(int c); return 12'(16 * (c + 1)); endfunction
    function automatic logic [11:0] CNT(int c); return 12'(16 * (c + 1) + 4); endfunction
    function automatic logic [11:0] TOP(int c); return 12'(16 * (c + 1) + 8); endfunction
    function automatic logic [11:0] CMP(int c); return 12'(16 * (c + 1) + 12); endfunction

    int errors = 0;
    task automatic check(input string what, input logic [31:0] got, input logic [31:0] exp);
        if (got !== exp) begin
            errors++;
            $display("ERROR %0t: %s = %0d (%h), expected %0d (%h)", $time, what, got, got, exp, exp);
        end
    endtask

    task automatic check_range(input string what, input int got, input int lo, input int hi);
        if (got < lo || got > hi) begin
            errors++;
            $display("ERROR %0t: %s = %0d, expected %0d..%0d", $time, what, got, lo, hi);
        end
    endtask

    task automatic wait_edge(input int bit_i, input bit level, inout int t);
        logic prev;
        prev = tout[bit_i];
        forever begin
            @(posedge clk);
            t++;
            if (tout[bit_i] == level && prev != level) break;
            prev = tout[bit_i];
        end
    endtask

    task automatic measure(input int bit_i, input int n, output int period, output int high);
        int t, t_rise, t_fall;
        t = 0;
        wait_edge(bit_i, 1, t);
        t_rise = t;
        wait_edge(bit_i, 0, t);
        t_fall = t;
        repeat (n) wait_edge(bit_i, 1, t);
        period = (t - t_rise) / n;
        high = t_fall - t_rise;
    endtask

    initial begin
        logic [31:0] r;
        int period, high;

        repeat (3) @(posedge clk);
        rst_n = 1;

        for (int c = 0; c < CH; c++) begin
            wr(CNT(c), 32'h1000 + c);
            wr(TOP(c), 32'h2000 + c);
            wr(CMP(c), 32'h3000 + c);
        end
        for (int c = 0; c < CH; c++) begin
            rd(CNT(c), r); check("CNT", r, 32'h1000 + c);
            rd(TOP(c), r); check("TOP", r, 32'h2000 + c);
            rd(CMP(c), r); check("CMP", r, 32'h3000 + c);
        end
        wr(CFG(2), 32'h0715);
        rd(CFG(2), r); check("CFG", r, 32'h0715);
        wr(CFG(2), 0);

        wr(TOP(0), 9); wr(CMP(0), 3); wr(CNT(0), 9);
        wr(CTRL, 32'h1);
        measure(0, 3, period, high);
        check("PWM period (clks)", period, 160);
        check("PWM high (clks)", high, 48);
        measure(4, 2, period, high);
        check("complement period", period, 160);
        check("complement high", high, 112);
        rd(STATUS, r); check("wrap flag", r[0], 1);
        wr(STATUS, 32'h1);
        rd(STATUS, r); check_range("wrap flag cleared or set again", r[0], 0, 1);
        repeat (200) @(posedge clk);
        rd(STATUS, r); check("wrap flag again", r[0], 1);
        for (int i = 0; i < 8; i++) begin
            rd(CNT(0), r);
            check_range("CNT while running", r, 0, 9);
        end
        wr(CFG(0), 32'h2);
        repeat (200) @(posedge clk);
        measure(0, 2, period, high);
        check("inverted high", high, 112);
        wr(CFG(0), 0);

        wr(PRESCALE, 2);
        wr(TOP(1), 4); wr(CMP(1), 1); wr(CNT(1), 4);
        wr(CTRL, 32'h3);
        measure(1, 2, period, high);
        check("prescaled period", period, 240);
        check("prescaled high", high, 48);
        wr(PRESCALE, 0);

        wr(CTRL, 32'h0);
        wr(STATUS, 32'hff);
        wr(CFG(2), 32'h1);
        wr(TOP(2), 5); wr(CMP(2), 0); wr(CNT(2), 3);
        wr(CTRL, 32'h4);
        repeat (6 * W + 10) @(posedge clk);
        rd(CTRL, r); check("one-shot stopped", r[2], 0);
        rd(STATUS, r); check("one-shot wrap flag", r[2], 1);
        rd(CNT(2), r); check("one-shot reloaded", r, 5);
        repeat (4 * W) @(posedge clk);
        rd(CNT(2), r); check("one-shot stays", r, 5);

        wr(CFG(3), 32'h0204);
        wr(TOP(3), 999); wr(CMP(3), 0); wr(CNT(3), 999);
        wr(STATUS, 32'hff);
        wr(CTRL, 32'h8);
        repeat (800) @(posedge clk);
        tin[2] = 1;
        repeat (3 * W) @(posedge clk);
        rd(STATUS, r); check("capture flag", r[7], 1);
        rd(CMP(3), r); check_range("captured CNT", r, 999 - 50 - 4, 999 - 50 + 1);
        tin[2] = 0;
        wr(CFG(3), 32'h020c);
        wr(STATUS, 32'hf0);
        repeat (100) @(posedge clk);
        tin[2] = 1;
        repeat (100) @(posedge clk);
        rd(STATUS, r); check("no capture on rising (fall mode)", r[7], 0);
        tin[2] = 0;
        repeat (3 * W) @(posedge clk);
        rd(STATUS, r); check("capture on falling", r[7], 1);

        wr(CTRL, 32'h0);
        wr(CFG(1), 32'h0310);
        wr(TOP(1), 1000); wr(CNT(1), 1000);
        wr(CTRL, 32'h2);
        repeat (20 * W) @(posedge clk);
        rd(CNT(1), r); check("gated: no count", r, 1000);
        tin[3] = 1;
        repeat (20 * W) @(posedge clk);
        tin[3] = 0;
        repeat (4) @(posedge clk);
        rd(CNT(1), r); check_range("gated: counted", r, 1000 - 21, 1000 - 19);

        begin
            logic [31:0] t0, t1, now;
            rd(TIME, t0);
            repeat (1000) @(posedge clk);
            rd(TIME, t1);
            check_range("TIME advance", int'(t1 - t0), 1000, 1200);
            check("TIME = the counter", (dut.time_q - t1) < 200, 1);
            rd(TIMECMP, r); check("TIMECMP reset", r, 32'hFFFF_FFFF);
            check("no match yet", irq_time, 0);
            now = dut.time_q;
            wr(TIMECMP, now + 600);
            rd(TIMECMP, r); check("TIMECMP", r, now + 600);
            repeat (300) @(posedge clk);
            check("match not yet", irq_time, 0);
            repeat (300) @(posedge clk);
            check("match flag", irq_time, 1);
            rd(STATUS, r); check("STATUS.TIMECMP", r[8], 1);
            repeat (100) @(posedge clk);
            check("flag held", irq_time, 1);
            wr(STATUS, 32'h100);
            check("cleared by STATUS", irq_time, 0);
            now = dut.time_q;
            wr(TIMECMP, now + 100);
            repeat (200) @(posedge clk);
            check("match 2", irq_time, 1);
            wr(TIMECMP, 32'hFFFF_FFFF);
            check("cleared by a TIMECMP write", irq_time, 0);
        end

        wr(CTRL, 32'h0);
        for (int c = 0; c < 4; c++) wr(CFG(c), 32'h0);
        wr(12'h88, 32'h5);
        rd(CTRL, r); check("CTRL_SET", r, 5);
        wr(12'h88, 32'h2);
        rd(CTRL, r); check("CTRL_SET more", r, 7);
        wr(12'h8C, 32'h4);
        rd(CTRL, r); check("CTRL_CLR", r, 3);
        rd(12'h88, r); check("CTRL_SET reads CTRL", r, 3);
        wr(CTRL, 32'h0);
        wr(CFG(0), 32'h1); wr(TOP(0), 40); wr(CNT(0), 0); wr(CMP(0), 10);
        wr(CTRL, 32'h1);
        repeat (60 * W) @(posedge clk);
        wr(12'h88, 32'h2);
        rd(CTRL, r); check("one-shot stopped, channel 1 started", r, 2);
        wr(12'h8C, 32'h2);
        rd(CTRL, r); check("CTRL_CLR all", r, 0);
        wr(CFG(0), 32'h0);

        if (errors == 0) $display("PASS");
        else $display("FAIL: %0d errors", errors);
        $finish;
    end

    initial begin
        #5ms;
        $display("FAIL: timeout");
        $finish;
    end

endmodule

`default_nettype wire

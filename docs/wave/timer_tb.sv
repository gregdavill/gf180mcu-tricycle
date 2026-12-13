`timescale 1ns / 1ps
`default_nettype none

module wave_timer;
    logic clk = 1'b0, rst_n = 1'b0;
    always #10 clk = ~clk;

    logic rx_vld = 1'b0, rx = 1'b0;
    wire  tx_vld, tx;

    wire  [7:0] tout;
    logic [7:0] tin = '0;
    wire  [3:0] irq;
    wire        irq_time;

    timer #(
        .W  (16),
        .CH (4),
        .NIN(8)
    ) dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .timer_out(tout), .timer_in(tin), .irq_o(irq), .irq_time
    );

    `include "gpio_sbus.svh"

    wire [3:0] bitc = dut.bitc;
    wire first = dut.first;
    wire pass = !dut.bitc[3];
    wire stb = dut.stb_i;
    wire ack = dut.ack_o;
    wire acc = dut.acc;
    wire run0 = dut.run[0];
    wire out0 = tout[0];
    wire out4 = tout[4];
    wire wrap0 = dut.wrap_f[0];
    wire cap2 = dut.cap_f[2];
    wire irq0 = irq[0];
    wire irq2 = irq[2];
    wire in0 = tin[0];
    wire in_s2 = dut.gen_ch[2].in_s;
    wire in_p2 = dut.gen_ch[2].in_p;
    wire pend2 = dut.gen_ch[2].cap_pend;
    wire capt2 = dut.gen_ch[2].capt;
    wire tick = dut.tick;
    wire [31:0] time_q = dut.time_q;
    wire [31:0] tcmp = dut.tcmp;
    wire tcmp_f = dut.tcmp_f;
    logic [15:0] cnt0, cnt1, cmp2;
    always_ff @(posedge clk) if (dut.first) begin
        cnt0 <= dut.gen_ch[0].cnt;
        cnt1 <= dut.gen_ch[1].cnt;
        cmp2 <= dut.gen_ch[2].cmp;
    end

    localparam logic [11:0] CTRL = 12'h00, STATUS = 12'h04, PRESCALE = 12'h08,
        TIMECMP = 12'h84, CTRL_SET = 12'h88;
    function automatic logic [11:0] chr(int c, int r);
        return 12'(16 * (c + 1) + 4 * r);
    endfunction

    logic [31:0] r;
    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, wave_timer);
        repeat (3) @(posedge clk);
        rst_n <= 1'b1;
        @(posedge clk);
        sb_wr(chr(0, 2), 32'd3);
        sb_wr(chr(0, 3), 32'd2);
        sb_wr(chr(0, 1), 32'd3);
        sb_wr(chr(2, 2), 32'hFFFF);
        sb_wr(chr(2, 1), 32'hFFFF);
        sb_wr(chr(2, 3), 32'h0000_0000);
        sb_wr(chr(2, 0), 32'h0000_0004);
        while (dut.bitc != 4'd9) @(posedge clk);
        sb_wr(chr(1, 1), 32'h0000_0123);
        sb_wr(CTRL_SET, 32'h0000_0005);
        repeat (12 * 16) @(posedge clk);
        while (dut.bitc != 4'd10) @(posedge clk);
        #12 tin[0] = 1'b1;
        repeat (40) @(posedge clk);
        sb_wr(TIMECMP, dut.time_q + 32'd80);
        repeat (40) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

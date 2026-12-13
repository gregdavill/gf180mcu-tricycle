`timescale 1ns / 1ps
`default_nettype none

module gpio_tb;
    parameter int W = 32;
    localparam logic [W-1:0] INIT_ALT = W'(6'h2a);
    localparam logic [W-1:0] M = '1;

    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    logic [W-1:0] pin_in = '0, alt_out = '0, alt_dir = '0;
    wire  [W-1:0] alt_in, alt, out, dir, pu, pd, slew, schmit;
    wire  [  3:0] irq;

    gpio #(
        .GPIO_NUM(W),
        .INIT_ALT(INIT_ALT)
    ) dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .alt_in_o(alt_in), .alt_out_i(alt_out), .alt_dir_i(alt_dir), .io_alt_o(alt),
        .io_out_o(out), .io_dir_o(dir), .io_in_i(pin_in),
        .io_pu_o(pu), .io_pd_o(pd), .io_slew_o(slew), .io_schmit_o(schmit),
        .irq_o(irq)
    );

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

    localparam logic [11:0] OUT = 12'h00, OUT_SET = 12'h04, OUT_CLR = 12'h08, OUT_TOG = 12'h0c,
        DIR = 12'h10, DIR_SET = 12'h14, PU = 12'h20, PD = 12'h30, IN = 12'h40,
        SLEW = 12'h80, SCHMIT = 12'h84, ALT = 12'h88, IRQ_PEND = 12'ha0;
    localparam int OFF = 0, HIGH = 1, LOW = 5, RISE = 2, FALL = 6, BOTH = 3;
    function automatic logic [11:0] irq_cfg(input int line, input int m);
        return 12'h100 + 12'(((line << 3) | m) << 2);
    endfunction

    task automatic pulse(input int pin, input logic v);
        @(negedge clk);
        pin_in[pin] = v;
        @(negedge clk);
        pin_in[pin] = !v;
    endtask
    task automatic set_pin(input int pin, input logic v);
        @(negedge clk);
        pin_in[pin] = v;
        @(negedge clk);
        @(negedge clk);
    endtask

    int pu_changes = 0;
    always @(pu) pu_changes++;

    initial begin
        logic [31:0] r;

        repeat (3) @(posedge clk);
        rst_n = 1;

        rd(OUT, r); check("OUT reset", r, 0);
        check("SLEW reset (pads)", slew, M);
        check("SCHMIT reset (pads)", schmit, M);
        rd(SLEW, r); check("SLEW write-only", r, 0);
        rd(ALT, r); check("ALT reset", r, 32'(INIT_ALT));
        check("slew pads", slew, M);

        wr(ALT, 0);
        wr(OUT, 32'h1234_5678); rd(OUT, r); check("OUT", r, 32'h1234_5678 & 32'(M));
        check("out pads", out, W'(32'h1234_5678));
        wr(DIR, 32'h0f0f_f0f0); rd(DIR, r); check("DIR", r, 32'h0f0f_f0f0 & 32'(M));
        check("dir pads", dir, W'(32'h0f0f_f0f0));
        wr(PD, 32'h5555_aaaa); check("PD pads", pd, W'(32'h5555_aaaa));
        wr(SLEW, 32'h0000_00ff); check("SLEW pads", slew, W'(32'h0000_00ff));
        wr(SCHMIT, 32'hff00_0000);
        check("schmit pads", schmit, W'(32'hff00_0000));

        wr(OUT, 32'h0000_00f0);
        wr(OUT_SET, 32'h0000_0101); rd(OUT, r); check("OUT_SET", r, 32'h0000_01f1);
        wr(OUT_CLR, 32'h0000_0030); rd(OUT, r); check("OUT_CLR", r, 32'h0000_01c1);
        wr(OUT_TOG, 32'h0000_0303); rd(OUT, r); check("OUT_TOG", r, 32'h0000_02c2);
        wr(OUT, 32'hffff_ffff, 4'b0010); rd(OUT, r); check("OUT byte lane 1", r, 32'h0000_ffc2 & 32'(M));
        wr(DIR, 0);
        wr(DIR_SET, 32'h8000_0001); rd(DIR, r); check("DIR_SET", r, 32'h8000_0001 & 32'(M));

        pu_changes = 0;
        wr(PU, 32'hdead_beef);
        check("PU pads", pu, W'(32'hdead_beef));
        rd(PU, r); check("PU write-only", r, 0);
        check("pu changes per write", pu_changes, 1);

        pin_in = W'(32'hcafe_f00d);
        @(negedge clk);
        rd(IN, r); check("IN", r, 32'hcafe_f00d & 32'(M));

        alt_out = '1;
        alt_dir = '1;
        wr(OUT, 0); wr(DIR, 0);
        wr(ALT, 32'h0000_000a);
        check("ALT out", out, W'(32'h0000_000a));
        check("ALT dir", dir, W'(32'h0000_000a));
        check("ALT in", alt_in, W'(32'hcafe_f00d & 32'h0000_000a));
        wr(12'h8c, 32'h0000_0011);
        rd(ALT, r); check("ALT_SET", r, 32'h0000_001b);
        wr(12'h90, 32'h0000_0003);
        rd(ALT, r); check("ALT_CLR", r, 32'h0000_0018);
        rd(12'h8c, r); check("ALT_SET reads ALT", r, 32'h0000_0018);
        wr(12'h90, 32'h0000_0001);
        rd(ALT, r); check("ALT_CLR of a clear bit", r, 32'h0000_0018);
        wr(ALT, 32'h0000_000a);

        rd(12'h44, r); check("unknown reads 0", r, 0);
        wr(12'h44, 32'hffff_ffff);
        check("unknown write ignored", pu, W'(32'hdead_beef));

        pin_in = '0;
        rd(IRQ_PEND, r); check("IRQ_PEND reset", r, 0);
        check("irq reset", 32'(irq), 0);
        rd(irq_cfg(0, HIGH), r); check("IRQ_CFG write-only", r, 0);
        wr(irq_cfg(0, HIGH), 32'h8);
        check("level: low pin", 32'(irq), 0);
        set_pin(3, 1);
        check("level high: line 0", 32'(irq), 32'h1);
        rd(IRQ_PEND, r); check("level high: PEND", r, 32'h8);
        wr(IRQ_PEND, 32'h8);
        check("level high: W1C ignored", 32'(irq), 32'h1);
        set_pin(3, 0);
        check("level high: pin low again", 32'(irq), 0);
        rd(IRQ_PEND, r); check("level high: PEND 0", r, 0);
        wr(irq_cfg(1, LOW), 32'h10);
        repeat (2) @(negedge clk);
        check("level low: line 1", 32'(irq), 32'h2);
        set_pin(4, 1);
        check("level low: pin high", 32'(irq), 0);
        wr(irq_cfg(1, OFF), 32'h10);
        set_pin(4, 0);
        check("off: no interrupt", 32'(irq), 0);
        set_pin(3, 1);
        wr(irq_cfg(0, OFF), 32'h8);
        check("off clears PEND", 32'(irq), 0);
        set_pin(3, 0);

        wr(irq_cfg(2, RISE), 32'h20);
        pulse(5, 1);
        repeat (3) @(negedge clk);
        check("rise: line 2", 32'(irq), 32'h4);
        rd(IRQ_PEND, r); check("rise: PEND", r, 32'h20);
        wr(IRQ_PEND, 32'h10);
        check("rise: W1C of another bit", 32'(irq), 32'h4);
        wr(IRQ_PEND, 32'h20);
        check("rise: W1C", 32'(irq), 0);
        rd(IRQ_PEND, r); check("rise: PEND cleared", r, 0);
        set_pin(5, 1);
        wr(IRQ_PEND, 32'h20);
        set_pin(5, 0);
        check("rise: falling edge ignored", 32'(irq), 0);
        set_pin(6, 1);
        wr(irq_cfg(3, FALL), 32'h40);
        pulse(6, 0);
        repeat (2) @(negedge clk);
        check("fall: line 3", 32'(irq), 32'h8);
        wr(IRQ_PEND, 32'h40);
        check("fall: W1C", 32'(irq), 0);
        set_pin(6, 0);
        wr(IRQ_PEND, 32'h40);
        set_pin(6, 1);
        check("fall: rising edge ignored", 32'(irq), 0);
        wr(irq_cfg(3, FALL), 32'h40);
        set_pin(6, 0);
        check("fall: pending", 32'(irq), 32'h8);
        wr(irq_cfg(3, BOTH), 32'h40);
        check("a configuration write clears PEND", 32'(irq), 0);
        pulse(6, 1);
        repeat (2) @(negedge clk);
        rd(IRQ_PEND, r); check("both: rise", r, 32'h40);
        wr(IRQ_PEND, 32'h40);
        rd(IRQ_PEND, r); check("both: cleared", r, 0);
        set_pin(6, 1);
        wr(IRQ_PEND, 32'h40);
        set_pin(6, 0);
        rd(IRQ_PEND, r); check("both: fall", r, 32'h40);
        check("both: line 3", 32'(irq), 32'h8);
        wr(IRQ_PEND, 32'h40);

        pin_in[7] = 1'b1;
        wr(irq_cfg(2, FALL), 32'h80);
        pulse(5, 1);
        pulse(7, 0);
        repeat (2) @(negedge clk);
        rd(IRQ_PEND, r); check("OR: PEND", r, 32'ha0);
        check("OR: line 2", 32'(irq), 32'h4);
        wr(IRQ_PEND, 32'h20);
        check("OR: one cleared", 32'(irq), 32'h4);
        wr(IRQ_PEND, 32'h80);
        check("OR: both cleared", 32'(irq), 0);

        wr(irq_cfg(1, RISE), 32'h0000_0300, 4'b0001);
        pulse(8, 1);
        repeat (2) @(negedge clk);
        check("byte lane 0 only: pin 8 not configured", 32'(irq), 0);
        wr(irq_cfg(1, RISE), 32'h0000_0300, 4'b0010);
        pulse(9, 1);
        repeat (2) @(negedge clk);
        check("byte lane 1: pin 9", 32'(irq), 32'h2);
        rd(IRQ_PEND, r); check("byte lane 1: PEND", r, 32'h200);
        wr(IRQ_PEND, 32'hffff_ffff, 4'b0001);
        check("W1C byte lane 0 does not clear pin 9", 32'(irq), 32'h2);
        wr(IRQ_PEND, 32'hffff_ffff);
        check("W1C all", 32'(irq), 0);
        wr(irq_cfg(0, RISE), 32'(1) << (W - 1));
        pulse(W - 1, 1);
        repeat (2) @(negedge clk);
        rd(IRQ_PEND, r); check("last pin: PEND", r, 32'(1) << (W - 1));
        check("last pin: line 0", 32'(irq), 32'h1);
        wr(irq_cfg(0, OFF), 32'hffff_ffff);
        rd(IRQ_PEND, r); check("all off", r, 0);

        if (errors == 0) $display("PASS");
        else $display("FAIL: %0d errors", errors);
        $finish;
    end

    initial begin
        #2ms;
        $display("FAIL: timeout");
        $finish;
    end
endmodule

`default_nettype wire

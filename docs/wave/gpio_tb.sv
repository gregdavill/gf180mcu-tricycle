`timescale 1ns / 1ps
`default_nettype none

module wave_gpio;
    logic clk = 1'b0, rst_n = 1'b0;
    always #10 clk = ~clk;

    logic rx_vld = 1'b0, rx = 1'b0;
    wire  tx_vld, tx;

    logic [31:0] pad_y = '0;
    logic [31:0] i_rise;
    always_ff @(posedge clk) i_rise <= pad_y;

    wire [31:0] alt_in, alt, out, dir, pu, pd, slew, schmit;

    gpio #(
        .GPIO_NUM(32),
        .INIT_ALT(32'h0000_00FC),
        .INIT_PU (32'h4000_00C4)
    ) dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .alt_in_o(alt_in), .alt_out_i('0), .alt_dir_i('0), .io_alt_o(alt),
        .io_out_o(out), .io_dir_o(dir), .io_in_i(i_rise),
        .io_pu_o(pu), .io_pd_o(pd), .io_slew_o(slew), .io_schmit_o(schmit)
    );

    `include "gpio_sbus.svh"

    wire out0 = out[0];
    wire so0 = dut.chain[0];
    wire so31 = dut.chain[31];
    wire pad0 = pad_y[0];
    wire in0 = i_rise[0];
    wire shift = dut.s_sh_i;
    wire stb = dut.stb_i;
    wire ack = dut.ack_o;
    wire cap = dut.cap;
    wire upd = dut.upd;

    logic [31:0] r;
    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, wave_gpio);
        repeat (3) @(posedge clk);
        rst_n <= 1'b1;
        repeat (4) @(posedge clk);
        sb_wr(12'h004, 32'h0000_0001);
        repeat (2) @(posedge clk);
        sb_wr(12'h008, 32'h0000_0002);
        repeat (2) @(posedge clk);
        #12 pad_y[0] = 1'b1;
        repeat (3) @(posedge clk);
        sb_rd(12'h040, r);
        repeat (4) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

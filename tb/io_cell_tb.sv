`timescale 1ns / 1ps
`default_nettype none

module io_cell_tb;
    localparam int N = 20000;
    localparam real T = 10.0;

    logic clk = 1'b0;
    logic rst_n = 1'b0;
    logic o_rise = 1'b0, o_fall = 1'b0, oe = 1'b0, pad_y = 1'b0;

    always #(T / 2) clk = ~clk;

    wire ddr_a, ddr_oe, ddr_i_rise, ddr_i_fall;
    wire sdr_a, sdr_oe, sdr_i_rise, sdr_i_fall;

    io_cell #(.DDR_OUT(1), .DDR_IN(1)) u_ddr (
        .clk(clk), .rst_n(rst_n),
        .o_rise(o_rise), .o_fall(o_fall), .oe(oe),
        .i_rise(ddr_i_rise), .i_fall(ddr_i_fall),
        .pad_a(ddr_a), .pad_oe(ddr_oe), .pad_y(pad_y)
    );

    io_cell #(.DDR_OUT(0), .DDR_IN(0)) u_sdr (
        .clk(clk), .rst_n(rst_n),
        .o_rise(o_rise), .o_fall(o_fall), .oe(oe),
        .i_rise(sdr_i_rise), .i_fall(sdr_i_fall),
        .pad_a(sdr_a), .pad_oe(sdr_oe), .pad_y(pad_y)
    );

    int errors = 0;

    task automatic check(input string what, input logic got, input logic exp);
        if (got !== exp) begin
            errors++;
            if (errors <= 10)
                $display("ERROR %0t: %s = %b, expected %b", $time, what, got, exp);
        end
    endtask

    int  ddr_toggles = 0;
    bit  count_toggles = 0;
    always @(ddr_a) if (count_toggles) ddr_toggles++;

    logic exp_rise, exp_fall, exp_oe, y_hi, y_lo, prev_y_hi, prev_y_lo;
    logic last_a;
    int   sdr_changes = 0;

    initial begin
        repeat (3) @(posedge clk);
        #(T / 4);
        check("ddr_oe in reset", ddr_oe, 1'b0);
        check("sdr_oe in reset", sdr_oe, 1'b0);
        check("ddr_a in reset", ddr_a, 1'b0);
        check("sdr_a in reset", sdr_a, 1'b0);
        @(posedge clk);
        #1 rst_n = 1'b1;

        prev_y_hi = 1'bx;
        prev_y_lo = 1'bx;
        last_a = 1'b0;
        for (int n = 0; n < N; n++) begin
            bit sdr_phase;
            sdr_phase = (n >= N / 2);

            @(posedge clk);
            exp_rise = o_rise;
            exp_fall = o_fall;
            exp_oe   = oe;

            #1;
            o_rise = $urandom;
            o_fall = sdr_phase ? o_rise : 1'($urandom);
            oe     = $urandom;
            if (n == N / 2 + 2) begin
                count_toggles = 1;
                last_a = ddr_a;
            end else if (count_toggles) begin
                if (exp_rise !== last_a) sdr_changes++;
                last_a = exp_rise;
            end

            #(T / 4 - 1);
            check("ddr_a high", ddr_a, exp_rise);
            check("sdr_a high", sdr_a, exp_rise);
            check("ddr_oe", ddr_oe, exp_oe);
            check("sdr_oe", sdr_oe, exp_oe);
            if (n > 0) begin
                check("ddr_i_rise", ddr_i_rise, prev_y_lo);
                check("ddr_i_fall", ddr_i_fall, prev_y_hi);
                check("sdr_i_rise", sdr_i_rise, prev_y_lo);
                check("sdr_i_fall", sdr_i_fall, prev_y_lo);
            end
            #(T / 8);
            y_hi = $urandom;
            pad_y = y_hi;

            #(T / 2 - T / 8);
            check("ddr_a low", ddr_a, exp_fall);
            check("sdr_a low", sdr_a, exp_rise);
            #(T / 8);
            y_lo = $urandom;
            pad_y = y_lo;

            prev_y_hi = y_hi;
            prev_y_lo = y_lo;
        end

        if (ddr_toggles != sdr_changes) begin
            errors++;
            $display("ERROR: DDR cell at SDR toggled %0d times for %0d data changes",
                     ddr_toggles, sdr_changes);
        end

        if (errors == 0)
            $display("PASS: %0d cycles, %0d SDR-mode toggles on the DDR cell", N, ddr_toggles);
        else
            $display("FAIL: %0d errors", errors);
        $finish;
    end

endmodule

`default_nettype wire

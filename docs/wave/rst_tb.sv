`timescale 1ns / 1ns
`default_nettype none

module rst_wave_tb;
    localparam int NP = 54;
    logic clk = 1'b0, rst_n = 1'b1;
    always #10 clk = ~clk;
    int scen = 0;

    logic [NP-1:0] pad_in;
    assign pad_in = {1'b1, 1'b0, {(NP - 2) {1'b1}}};

    chip_core #(.NUM_BIDIR_PADS(NP)) u_core (
        .clk, .rst_n,
        .bidir_in(pad_in), .bidir_out(), .bidir_oe(), .bidir_cs(), .bidir_sl(),
        .bidir_ie(), .bidir_pu(), .bidir_pd()
    );

    wire rst_n_sync_r0 = u_core.rst_n_sync_r[0];
    wire rst_n_por = u_core.rst_n_por;
    wire rst_n_sync = u_core.rst_n_sync;
    wire core0_rst = u_core.gen_proc_wrapper[0].u_proc_wrapper.core_rst;
    wire core1_rst = u_core.gen_proc_wrapper[1].u_proc_wrapper.core_rst;
    wire core0_req = u_core.gen_proc_wrapper[0].u_proc_wrapper.m_req;
    wire [31:0] core0_adr = u_core.gen_proc_wrapper[0].u_proc_wrapper.wb_adr;
    wire core0_stb = u_core.gen_proc_wrapper[0].u_proc_wrapper.wb_stb;
    wire [2:0] run = u_core.core_run;
    wire irq_sof = u_core.irq_sof;

    initial begin
`ifdef VCD
        $dumpfile(`VCD);
`else
        $dumpfile("rst.vcd");
`endif
        $dumpvars(1, rst_wave_tb);
        $dumpvars(1, u_core.gen_proc_wrapper[0].u_proc_wrapper);
        #1 rst_n = 1'b0;
        repeat (3) @(posedge clk);
        #3 rst_n = 1'b1;
        repeat (60) @(posedge clk);
        scen = 1;
        #7 rst_n = 1'b0;
        repeat (3) @(posedge clk);
        #7 rst_n = 1'b1;
        repeat (40) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

`timescale 1ns / 1ps
`default_nettype none

module wave_sysctl;
    localparam int N = 3;
    logic clk = 1'b0, rst_n = 1'b0;
    always #10 clk = ~clk;

    logic [1:0] rst_n_sync_r;
    logic       rst_n_por, rst_n_sync;
    wire        wdt_rst;
    logic       ndmreset = 1'b0;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) rst_n_sync_r <= '0;
        else rst_n_sync_r <= {rst_n_sync_r[0], 1'b1};
    end
    assign rst_n_por = rst_n_sync_r[1];
    always_ff @(posedge clk or negedge rst_n_por) begin
        if (!rst_n_por) rst_n_sync <= 1'b0;
        else rst_n_sync <= !(ndmreset || wdt_rst);
    end

    logic rx_vld = 1'b0, rx = 1'b0, cm_rx_vld = 1'b0, cm_rx = 1'b0;
    wire  tx_vld, tx, cm_tx_vld, cm_tx;
    wire  [N-1:0] core_run;
    logic [N-1:0] core_held;
    wire          irq_wdt;
    logic         halted = 1'b0;

    sysctl #(
        .NUM_CORES(N),
        .PRE_BITS (2)
    ) u_sysctl (
        .clk_i(clk), .rst_n(rst_n_sync), .rst_n_por,
        .rx_vld, .rx, .tx_vld, .tx,
        .core_run, .core_held,
        .halted, .ndmreset, .irq_wdt, .wdt_rst
    );

    wire [N-1:0] cm_sel;
    wire         cm_we;
    wire [  8:0] cm_adr;
    wire [  7:0] cm_wdat;
    logic [7:0]  cm_rdat [N];

    coremem #(
        .NUM_CORES(N),
        .MEMSIZE  (512)
    ) u_coremem (
        .clk_i(clk), .rst_n(rst_n_sync),
        .rx_vld(cm_rx_vld), .rx(cm_rx), .tx_vld(cm_tx_vld), .tx(cm_tx),
        .core_held, .hold(1'b0),
        .cm_sel, .cm_we, .cm_adr, .cm_wdat, .cm_rdat
    );

    logic [N-1:0] m_idle = '1, wb_stb = '0;
    logic [7:0] mem [N][512];
    genvar k;
    generate
        for (k = 0; k < N; k++) begin : gen_core
            wire rst_want = !core_run[k];
            always_ff @(posedge clk or negedge rst_n_sync) begin
                if (!rst_n_sync) core_held[k] <= 1'b1;
                else core_held[k] <= rst_want & (core_held[k] | (m_idle[k] & !wb_stb[k]));
            end
            always_ff @(posedge clk) begin
                if (cm_sel[k] && cm_we) mem[k][cm_adr] <= cm_wdat;
                if (cm_sel[k]) cm_rdat[k] <= mem[k][cm_adr];
            end
        end
    endgenerate

    `include "gpio_sbus.svh"

    task automatic cm_access(input bit w, input logic [11:0] a, input logic [3:0] s,
                             input logic [31:0] dat, output logic [31:0] r);
        logic [14:0] hdr;
        hdr = {a[11:2], s, w};
        for (int i = 0; i < 15 + (w ? 32 : 0); i++) begin
            cm_rx_vld <= 1'b1;
            cm_rx     <= i < 15 ? hdr[i] : dat[i-15];
            @(posedge clk);
        end
        cm_rx_vld <= 1'b0;
        cm_rx     <= 1'b0;
        r = 0;
        while (!cm_tx_vld) @(posedge clk);
        for (int i = 0; cm_tx_vld; i++) begin
            if (i < 32) r[i] = cm_tx;
            @(posedge clk);
        end
    endtask

    wire stb = u_sysctl.stb_i;
    wire ack = u_sysctl.ack_o;
    wire tick = u_sysctl.tick;
    wire expire = u_sysctl.expire;
    wire [15:0] wd_cnt = u_sysctl.wd_cnt;
    wire [4:0] pulse = u_sysctl.pulse;
    wire wd_en = u_sysctl.wd_en;
    wire kick_ok = u_sysctl.kick_ok;
    wire cause_wdt = u_sysctl.cause[0];
    wire idle1 = m_idle[1];
    wire cm_stb = u_coremem.stb_i;
    wire cm_ack = u_coremem.ack_o;
    wire cm_busy = u_coremem.busy;
    wire [2:0] cm_byte = u_coremem.bidx;
    wire cm_pend = u_coremem.pend;
    wire [7:0] cm_rdat1 = cm_rdat[1];
    wire [31:0] cm_dat_o = u_coremem.dat_o;
    wire cm_sel1 = cm_sel[1];
    wire cm_wr = u_coremem.busy && cm_we;
    wire held0 = core_held[0];
    wire held1 = core_held[1];
    wire [N-1:0] run_wr = u_sysctl.run_wr;

    initial begin
        mem[1][9'h010] = 8'hA0;
        mem[1][9'h011] = 8'h55;
        mem[1][9'h012] = 8'hA2;
        mem[1][9'h013] = 8'h77;
    end

    localparam logic [11:0] RUN = 12'h00, RUN_SET = 12'h08, RUN_CLR = 12'h0c, HELD = 12'h10,
        WDT_CTRL = 12'h20, WDT_LOAD = 12'h24, WDT_KICK = 12'h28, RSTCAUSE = 12'h30;

    logic [31:0] r;
    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, wave_sysctl);
        repeat (3) @(posedge clk);
        rst_n <= 1'b1;
        repeat (4) @(posedge clk);
        sb_wr(RUN, 32'h2);
        repeat (4) @(posedge clk);
        m_idle[1] <= 1'b0;
        sb_wr(RUN, 32'h0);
        repeat (3) @(posedge clk);
        m_idle[1] <= 1'b1;
        repeat (6) @(posedge clk);
        cm_access(1'b1, 12'h210, 4'h5, 32'h4433_2211, r);
        repeat (4) @(posedge clk);
        cm_access(1'b0, 12'h210, 4'hf, 32'h0, r);
        repeat (4) @(posedge clk);
        sb_wr(WDT_LOAD, 32'd40);
        sb_wr(WDT_CTRL, 32'h5A00_0005);
        while (u_sysctl.wd_cnt > 16'd26) @(posedge clk);
        sb_wr(WDT_KICK, 32'h0000_A5C3);
        repeat (8) @(posedge clk);
        sb_wr(WDT_LOAD, 32'd4);
        sb_wr(WDT_CTRL, 32'h5A00_0005);
        repeat (50) @(posedge clk);
        sb_rd(RSTCAUSE, r);
        $finish;
    end
endmodule

`default_nettype wire

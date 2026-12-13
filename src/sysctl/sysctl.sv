// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module sysctl #(
    parameter int unsigned NUM_CORES = 1,
    parameter int unsigned PRE_BITS  = 16
) (
    input logic clk_i,
    input logic rst_n,
    input logic rst_n_por,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    output logic [NUM_CORES-1:0] core_run,
    input  logic [NUM_CORES-1:0] core_held,

    input  logic halted,
    input  logic ndmreset,
    output logic irq_wdt,
    output logic wdt_rst
);

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, rbeat, d, q;
    logic [ 3:0] sel_i;
    logic [11:0] adr_i;
    logic [ 4:0] bidx;

    sbus_port #(
        .AW(10),
        .DW(32)
    ) u_port (
        .clk    (clk_i),
        .rst_n  (rst_n),
        .rx_vld (rx_vld),
        .rx     (rx),
        .tx_vld (tx_vld),
        .tx     (tx),
        .stb    (stb_i),
        .we     (we_i),
        .sel    (sel_i),
        .adr    (adr_i),
        .wbeat  (wbeat),
        .d      (d),
        .rbeat  (rbeat),
        .bidx   (bidx),
        .rsp_end(),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (q)
    );

    // -- Register map ---------------------------------------------------------
    localparam logic [9:0] RUN = 10'h0;
    localparam logic [9:0] INFO = 10'h1;
    localparam logic [9:0] RUN_SET = 10'h2;
    localparam logic [9:0] RUN_CLR = 10'h3;
    localparam logic [9:0] HELD = 10'h4;
    localparam logic [9:0] BOOT = 10'h5;
    localparam logic [9:0] WDT_CTRL = 10'h8;
    localparam logic [9:0] WDT_LOAD = 10'h9;
    localparam logic [9:0] WDT_KICK = 10'hA;
    localparam logic [9:0] WDT_STAT = 10'hB;
    localparam logic [9:0] RSTCAUSE = 10'hC;

    // -- Register decoding ----------------------------------------------------
    wire [9:0] reg_adr = adr_i[11:2];
    wire wb_active = stb_i && !ack_o;

    logic [NUM_CORES-1:0] run_wr, run_nxt;
    logic                 booted;
    wire run_acc = wb_active && we_i && sel_i[0] &&
                   (reg_adr == RUN || reg_adr == RUN_SET || reg_adr == RUN_CLR);
    always_comb begin
        case (reg_adr)
            RUN_SET: run_nxt = core_run | run_wr;
            RUN_CLR: run_nxt = core_run & ~run_wr;
            default: run_nxt = run_wr;
        endcase
        if (run_nxt == '0) run_nxt[0] = 1'b1;
    end

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            ack_o    <= 1'b0;
            core_run <= NUM_CORES'(1);
            run_wr   <= '0;
            booted   <= 1'b0;
        end else begin
            ack_o <= wb_active;
            if (wbeat && 32'(bidx) < NUM_CORES) run_wr[bidx[2:0]] <= d;
            if (run_acc) core_run <= run_nxt;
            if (wb_active && we_i && sel_i[0] && reg_adr == BOOT && run_wr[0]) booted <= 1'b1;
        end
    end

    // -- Watchdog -------------------------------------------------------------
    localparam logic [7:0] KEY = 8'h5A;
    localparam logic [15:0] KICK = 16'hA5C3;

    logic [15:0] wd_cnt, wd_load;
    logic [PRE_BITS-1:0] pre;
    logic        wd_en, wd_lock, wd_irqen;
    logic [ 2:0] wr_lo;
    logic        key_ok, kick_ok;
    logic [ 1:0] cause;
    logic [ 4:0] pulse;

    wire go_wr   = wb_active && we_i;
    wire ctrl_wr = go_wr && reg_adr == WDT_CTRL && key_ok && !wd_lock;
    wire kick_wr = go_wr && reg_adr == WDT_KICK;
    wire kick    = kick_wr && kick_ok;
    wire bad     = kick_wr && !kick_ok && wd_en;
    wire tick    = wd_en && !halted && pre == '1;
    wire expire  = (wd_en && wd_cnt == 16'd0) || bad;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            wd_cnt   <= '0;
            wd_load  <= 16'hFFFF;
            pre      <= '0;
            wd_en    <= 1'b0;
            wd_lock  <= 1'b0;
            wd_irqen <= 1'b0;
            wr_lo    <= '0;
            key_ok   <= 1'b0;
            kick_ok  <= 1'b0;
        end else begin
            if (wbeat) begin
                if (bidx == 5'd0) begin
                    key_ok  <= 1'b1;
                    kick_ok <= 1'b1;
                end
                if (bidx < 5'd3) wr_lo[bidx[1:0]] <= d;
                if (bidx >= 5'd24 && d != KEY[bidx[2:0]]) key_ok <= 1'b0;
                if (bidx < 5'd16 && d != KICK[bidx[3:0]]) kick_ok <= 1'b0;
                if (reg_adr == WDT_LOAD && !wd_lock && bidx < 5'd16) wd_load[bidx[3:0]] <= d;
            end
            if (wd_en && !halted) pre <= pre + 1'b1;
            if (tick && wd_cnt != 16'd0) wd_cnt <= wd_cnt - 16'd1;
            if (ctrl_wr) begin
                wd_en    <= wr_lo[0];
                wd_lock  <= wr_lo[1];
                wd_irqen <= wr_lo[2];
            end
            if ((ctrl_wr && wr_lo[0]) || kick) begin
                wd_cnt <= wd_load;
                pre    <= '0;
            end
        end
    end

    assign irq_wdt = wd_en && wd_irqen && (wd_cnt < {1'b0, wd_load[15:1]});

    // -- Reset cause ----------------------------------------------------------
    wire cause_clr = go_wr && reg_adr == RSTCAUSE;
    always_ff @(posedge clk_i or negedge rst_n_por) begin
        if (!rst_n_por) begin
            cause <= '0;
            pulse <= '0;
        end else begin
            if (pulse != 5'd0) pulse <= pulse - 5'd1;
            else if (expire) pulse <= 5'd16;
            if (cause_clr) cause <= cause & ~{wr_lo[1], wr_lo[0]};
            if (pulse == 5'd0 && expire) cause[0] <= 1'b1;
            if (ndmreset) cause[1] <= 1'b1;
        end
    end
    assign wdt_rst = pulse != 5'd0;

    // -- Register read --------------------------------------------------------
    logic [31:0] rd;
    always_comb begin
        case (reg_adr)
            RUN, RUN_SET, RUN_CLR: rd = 32'(core_run);
            INFO:     rd = 32'(NUM_CORES);
            HELD:     rd = 32'(core_held);
            BOOT:     rd = {31'd0, booted};
            WDT_CTRL: rd = {29'd0, wd_irqen, wd_lock, wd_en};
            WDT_LOAD: rd = {16'd0, wd_load};
            WDT_STAT: rd = {16'd0, wd_cnt};
            RSTCAUSE: rd = {30'd0, cause};
            default:  rd = 32'd0;
        endcase
    end
    assign q = rd[bidx];

    logic _unused;
    assign _unused = &{1'b0, sel_i[3:1], adr_i[1:0], rbeat};

endmodule

`default_nettype wire

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module gram #(
    parameter int unsigned INST_ID = 0
) (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    input  logic wrck,
    input  logic wrstn,
    input  logic select_wir,
    input  logic capture_wr,
    input  logic shift_wr,
    input  logic update_wr,
    input  logic wsi,
    output logic wso
);

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, rbeat, d, q;
    logic [ 3:0] sel_i;
    logic [11:0] adr_i;
    logic [ 4:0] beat;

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
        .bidx   (beat),
        .rsp_end(),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (q)
    );

    // -- Read data ------------------------------------------------------------
    logic [31:0] dat;
    assign q = dat[beat];

    logic       busy;
    logic [7:0] q1 [4];

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            busy  <= 1'b0;
            ack_o <= 1'b0;
            dat   <= '0;
        end else begin
            ack_o <= 1'b0;
            if (wbeat) dat <= {d, dat[31:1]};
            if (!busy) begin
                if (stb_i && !ack_o) begin
                    busy  <= !we_i;
                    ack_o <= we_i;
                end
            end else begin
                dat   <= {q1[3], q1[2], q1[1], q1[0]};
                busy  <= 1'b0;
                ack_o <= 1'b1;
            end
        end
    end

    // -- Access control -------------------------------------------------------
    wire go = stb_i && !ack_o && !busy;

    logic [4:0] ws;
    assign ws[0] = wsi;
    assign wso   = ws[4];

    for (genvar b = 0; b < 4; b++) begin : g_mem
        logic ce;
        assign ce = go && (!we_i || sel_i[b]);

        mbist_r1w_wrap #(
            .DEPTH     (512),
            .WIDTH     (8),
            .INST_ID   (INST_ID + b),
            .P2_CLK_MUX(1'b0)
        ) u_mem (
            .wrck      (wrck),
            .wrstn     (wrstn),
            .select_wir(select_wir),
            .capture_wr(capture_wr),
            .shift_wr  (shift_wr),
            .update_wr (update_wr),
            .wsi       (ws[b]),
            .wso       (ws[b+1]),

            .clk  (clk_i),
            .f_ce1(ce),
            .f_a1 (adr_i[10:2]),
            .f_d1 (dat[b*8+:8]),
            .f_we1(we_i),
            .f_q1 (q1[b]),

            .f_clk2  (clk_i),
            .f_rst2_n(rst_n),
            .f_ce2   (1'b0),
            .f_a2    ('0),
            .f_q2    (),

            .mbist_mode()
        );
    end

    logic _unused;
    assign _unused = &{1'b0, rbeat, adr_i[11], adr_i[1:0]};

endmodule

`default_nettype wire

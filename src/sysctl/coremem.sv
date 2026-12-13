// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module coremem #(
    parameter int unsigned NUM_CORES = 1,
    parameter int unsigned MEMSIZE = 512
) (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    input logic [NUM_CORES-1:0] core_held,
    input logic                 hold,

    output logic [  NUM_CORES-1:0] cm_sel,
    output logic                   cm_we,
    output logic [$clog2(MEMSIZE)-1:0] cm_adr,
    output logic [            7:0] cm_wdat,
    input  logic [            7:0] cm_rdat [NUM_CORES]
);

    localparam int unsigned AW = $clog2(MEMSIZE);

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

    // -- Data register --------------------------------------------------------
    logic [31:0] dat_i, dat_o;
    always_ff @(posedge clk_i) begin
        if (wbeat) dat_i <= {d, dat_i[31:1]};
    end
    assign q = dat_o[beat];

    // -- Byte sequencing ------------------------------------------------------
    logic       busy;
    logic [2:0] bidx;
    logic       pend;
    logic [1:0] bsel, cidx;
    logic [2:0] core;
    logic       valid;

    assign core = adr_i[11:9];
    assign valid = (32'(core) < NUM_CORES) && core_held[core];

    assign bsel = bidx[1:0];
    assign cidx = bsel - 2'd1;
    assign cm_we = we_i;
    assign cm_adr = {adr_i[AW-1:2], bsel};
    assign cm_wdat = dat_i[bsel*8+:8];

    always_comb begin
        cm_sel = '0;
        if (busy && valid && !hold) cm_sel[core] = we_i ? sel_i[bsel] : !bidx[2];
    end

    wire last = we_i ? (bsel == 2'd3) : bidx[2];

    // -- Beat control ---------------------------------------------------------
    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            busy  <= 1'b0;
            bidx  <= '0;
            pend  <= 1'b0;
            ack_o <= 1'b0;
            dat_o <= '0;
        end else begin
            ack_o <= 1'b0;
            if (!busy) begin
                if (stb_i && !ack_o) begin
                    busy  <= 1'b1;
                    bidx  <= '0;
                    pend  <= 1'b0;
                    dat_o <= '0;
                end
            end else if (hold) begin
                pend <= 1'b0;
                if (pend) bidx <= bidx - 3'd1;
            end else begin
                if (pend && valid) dat_o[cidx*8+:8] <= cm_rdat[core];
                if (we_i || !bidx[2]) bidx <= bidx + 3'd1;
                pend <= !we_i && !bidx[2];
                if (last) begin
                    busy  <= 1'b0;
                    ack_o <= 1'b1;
                end
            end
        end
    end

    logic _unused;
    assign _unused = &{1'b0, rbeat};

endmodule

`default_nettype wire

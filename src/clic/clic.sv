// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module clic (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    input  logic irq_ser,
    input  logic irq_sof,
    output logic irq_o
);

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, rbeat, bd;
    logic [ 3:0] sel_i;
    logic [11:0] adr12;
    wire  [ 7:0] adr_i = adr12[7:0];
    logic [31:0] dat_i;
    logic [31:0] dat_o;
    logic        ser_o, sh_o, sd_o;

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
        .adr    (adr12),
        .wbeat  (wbeat),
        .d      (bd),
        .rbeat  (rbeat),
        .bidx   (),
        .rsp_end(),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (dat_i[0])
    );

    always_ff @(posedge clk_i) begin
        if (wbeat) dat_i <= {bd, dat_i[31:1]};
        if (stb_i && sh_o) dat_i <= {sd_o, dat_i[31:1]};
        if (stb_i && ack_o && !we_i && !ser_o) dat_i <= dat_o;
        if (rbeat) dat_i <= {1'b0, dat_i[31:1]};
    end

    // -- Source index ---------------------------------------------------------
    logic [4:0] idx_q;
    wire  [4:0] cur = irq_sof ? 5'd0 : idx_q;
    wire        first = (cur == 5'd0);
    wire        last = (cur == 5'd31);

    logic [31:0] ie;
    logic        swi;
    logic        any_q, nxt_v;
    logic [4:0] last_q, nxt;

    wire ipb = first ? swi : irq_ser;

    // -- Register decoding ----------------------------------------------------
    wire [5:0] word = adr_i[7:2];
    wire       src_acc = stb_i && (word < 6'd32);
    wire       map_acc = stb_i && (word == 6'h20 || word == 6'h21);
    wire       nxt_acc = stb_i && (word == 6'h22);
    logic      pass_q, armed;
    wire       pass = first ? ((map_acc || (nxt_acc && armed)) && !ack_o) : pass_q;
    wire       at_src = src_acc && !ack_o && (cur == word[4:0]);

    wire ie_wr_map = pass && map_acc && we_i && (word == 6'h20) && sel_i[cur[4:3]];
    wire ie_wr_src = at_src && we_i && sel_i[1];
    wire ie_n = ie_wr_map ? dat_i[0] : ie_wr_src ? dat_i[8] : ie[0];
    wire act = ipb && ie_n;

    wire       any_n = (!first && any_q) || act;
    wire [4:0] last_n = act ? cur : first ? 5'd0 : last_q;

    assign ser_o = map_acc;
    assign sh_o  = pass && map_acc;
    assign sd_o  = (word == 6'h20) ? ie[0] : ipb;

    // -- Pending capture ------------------------------------------------------
    logic ip_cap, ie_cap;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            idx_q  <= '0;
            ie     <= '0;
            swi    <= 1'b0;
            any_q  <= 1'b0;
            last_q <= '0;
            nxt_v  <= 1'b0;
            nxt    <= '0;
            irq_o  <= 1'b0;
            pass_q <= 1'b0;
            armed  <= 1'b0;
            ack_o  <= 1'b0;
            ip_cap <= 1'b0;
            ie_cap <= 1'b0;
        end else begin
            idx_q  <= cur + 5'd1;
            ie     <= {ie_n, ie[31:1]};
            any_q  <= any_n;
            last_q <= last_n;
            if (last) begin
                irq_o <= any_n;
                nxt_v <= any_n;
                nxt   <= last_n;
            end

            armed <= nxt_acc && !ack_o;
            if (first) pass_q <= pass;
            else if (last) pass_q <= 1'b0;

            if (at_src) begin
                ip_cap <= ipb;
                ie_cap <= ie_n;
            end

            if (stb_i && we_i && !ack_o && sel_i[0] && (word == 6'h23)) swi <= dat_i[0];
            if (at_src && we_i && sel_i[0] && word == 6'd0) swi <= dat_i[0];

            ack_o <= !ack_o && stb_i && (at_src || (pass && last) ||
                                         !(src_acc || map_acc || nxt_acc));
        end
    end

    // -- Interrupt output -----------------------------------------------------
    always_comb begin
        if (word < 6'd32) dat_o = {8'hff, 8'hc0, 7'd0, ie_cap, 7'd0, ip_cap};
        else if (word == 6'h22) dat_o = nxt_v ? {27'd0, nxt} : 32'hffff_ffff;
        else if (word == 6'h23) dat_o = {31'd0, swi};
        else dat_o = 32'd0;
    end

endmodule

`default_nettype wire

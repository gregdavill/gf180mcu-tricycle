// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module timer #(
    parameter int W   = 16,
    parameter int CH  = 4,
    parameter int NIN = 8
) (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    output logic [2*CH-1:0] timer_out,
    input  logic [ NIN-1:0] timer_in,
    output logic [  CH-1:0] irq_o,
    output logic            irq_time
);

    localparam int BW = $clog2(W);

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, rbeat, bd, q_o;
    logic [ 3:0] sel_i;
    logic [ 4:0] bidx;
    logic [11:0] adr_i;
    logic [15:0] dat_i;
    logic [15:0] dat_o;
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
        .adr    (adr_i),
        .wbeat  (wbeat),
        .d      (bd),
        .rbeat  (rbeat),
        .bidx   (bidx),
        .rsp_end(),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (q_o)
    );

    always_ff @(posedge clk_i) begin
        if (wbeat && !bidx[4]) dat_i <= {bd, dat_i[15:1]};
        if (stb_i && sh_o) dat_i <= {sd_o, dat_i[15:1]};
        if (stb_i && ack_o && !we_i && !ser_o) dat_i <= dat_o;
        if (rbeat) dat_i <= {1'b0, dat_i[15:1]};
    end

    // -- Bit serial timing ----------------------------------------------------
    logic [BW-1:0] bitc;
    wire           first = (bitc == '0);
    wire           last = (bitc == BW'(W - 1));

    logic [7:0] reg_pre, pre_cnt;
    wire        tick = (pre_cnt == 8'd0);

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            bitc    <= '0;
            pre_cnt <= '0;
        end else begin
            bitc <= last ? '0 : bitc + 1'b1;
            if (first) pre_cnt <= tick ? reg_pre : pre_cnt - 8'd1;
        end
    end

    // -- Register decoding ----------------------------------------------------
    wire [1:0] reg_sel = adr_i[3:2];
    wire [3:0] page = adr_i[7:4];
    wire       ch_page = (page != 4'd0) && (32'(page) <= CH);
    wire       time_page = (page == 4'd8);
    wire       ring_acc = stb_i && ch_page && (reg_sel != 2'd0);
    logic      acc_q;
    wire       acc = first ? (ring_acc && !ack_o) : acc_q;

    assign ser_o = ring_acc;
    assign sh_o  = acc;
    wire wdat = dat_i[0];

    logic [CH-1:0] run, wrap_f, cap_f;
    logic [CH-1:0] wrap_set, cap_set, stop_set;
    logic [  10:0] cfg     [CH];
    logic [CH-1:0] ring_bit;

    // -- Channel slices -------------------------------------------------------
    genvar c;
    generate
        for (c = 0; c < CH; c = c + 1) begin : gen_ch
            wire       oneshot = cfg[c][0];
            wire       inv = cfg[c][1];
            wire       cap_en = cfg[c][2];
            wire       cap_fall = cfg[c][3];
            wire       gate = cfg[c][4];
            wire [2:0] in_sel = cfg[c][10:8];

            logic [W-1:0] cnt, top, cmp;
            logic step_q, reload_q, capt_q, borrow_q, nz_q, lt_q, zero, out_q;

            logic in_s, in_p, cap_pend;
            wire  edge_in = cap_fall ? (in_p && !in_s) : (!in_p && in_s);

            wire step_c = tick && run[c] && (!gate || in_s);
            wire reload_c = step_c && zero;
            wire step = first ? step_c : step_q;
            wire reload = first ? reload_c : reload_q;
            wire capt = first ? cap_pend : capt_q;
            wire borrow = first ? 1'b1 : borrow_q;

            wire mine = acc && we_i && (page == 4'(c + 1));
            wire c0 = cnt[0], t0 = top[0], m0 = cmp[0];
            wire cnt_n = (mine && reg_sel == 2'd1) ? wdat :
                         reload ? t0 : step ? (c0 ^ borrow) : c0;
            wire top_n = (mine && reg_sel == 2'd2) ? wdat : t0;
            wire cmp_n = (mine && reg_sel == 2'd3) ? wdat : capt ? c0 : m0;

            wire nz = (first ? 1'b0 : nz_q) | cnt_n;
            wire lt = (!cnt_n && cmp_n) || (!(cnt_n ^ cmp_n) && !first && lt_q);

            always_ff @(posedge clk_i) begin
                cnt <= {cnt_n, cnt[W-1:1]};
                top <= {top_n, top[W-1:1]};
                cmp <= {cmp_n, cmp[W-1:1]};
                borrow_q <= borrow && !c0;
                nz_q <= nz;
                lt_q <= lt;
                if (last) zero <= !nz;
            end

            always_ff @(posedge clk_i or negedge rst_n) begin
                if (!rst_n) begin
                    step_q   <= 1'b0;
                    reload_q <= 1'b0;
                    capt_q   <= 1'b0;
                    out_q    <= 1'b0;
                    in_s     <= 1'b0;
                    in_p     <= 1'b0;
                    cap_pend <= 1'b0;
                end else begin
                    in_s <= timer_in[in_sel];
                    in_p <= in_s;
                    if (first) begin
                        step_q   <= step_c;
                        reload_q <= reload_c;
                        capt_q   <= cap_pend;
                    end
                    if (last) out_q <= lt ^ inv;
                    if (cap_en && edge_in) cap_pend <= 1'b1;
                    else if (first) cap_pend <= 1'b0;
                end
            end

            assign wrap_set[c] = first && reload_c;
            assign stop_set[c] = first && reload_c && oneshot;
            assign cap_set[c] = first && cap_pend;

            always_comb begin
                case (reg_sel)
                    2'd1:    ring_bit[c] = c0;
                    2'd2:    ring_bit[c] = t0;
                    default: ring_bit[c] = m0;
                endcase
            end

            assign timer_out[c]      = out_q;
            assign timer_out[CH + c] = !out_q;
        end
    endgenerate

    // -- Register access ------------------------------------------------------
    always_comb begin
        sd_o = 1'b0;
        for (int i = 0; i < CH; i++) if (page == 4'(i + 1)) sd_o = ring_bit[i];
    end

    wire par_wr = stb_i && we_i && !ring_acc && !ack_o;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            acc_q   <= 1'b0;
            ack_o   <= 1'b0;
            run     <= '0;
            wrap_f  <= '0;
            cap_f   <= '0;
            reg_pre <= '0;
            for (int i = 0; i < CH; i++) cfg[i] <= '0;
        end else begin
            if (first) acc_q <= acc;
            else if (last) acc_q <= 1'b0;
            ack_o <= (stb_i && !ring_acc && !ack_o) || (acc && last);

            if (par_wr && page == 4'd0 && reg_sel == 2'd0) run <= dat_i[CH-1:0];
            else if (par_wr && time_page && reg_sel == 2'd2) run <= run & ~stop_set | dat_i[CH-1:0];
            else if (par_wr && time_page && reg_sel == 2'd3) run <= run & ~stop_set & ~dat_i[CH-1:0];
            else run <= run & ~stop_set;

            wrap_f <= wrap_set | (wrap_f & ~((par_wr && page == 4'd0 && reg_sel == 2'd1) ?
                                             dat_i[CH-1:0] : '0));
            cap_f <= cap_set | (cap_f & ~((par_wr && page == 4'd0 && reg_sel == 2'd1) ?
                                          dat_i[CH+3:4] : '0));
            if (par_wr && page == 4'd0 && reg_sel == 2'd2) reg_pre <= dat_i[7:0];
            for (int i = 0; i < CH; i++) begin
                if (par_wr && page == 4'(i + 1)) cfg[i] <= dat_i[10:0];
            end
        end
    end

    assign irq_o = wrap_f | cap_f;

    // -- Time compare ---------------------------------------------------------
    logic [31:0] time_q, time_snap, tcmp;
    logic        tcmp_f;
    wire         tcmp_wr = wbeat && time_page && reg_sel == 2'd1 && sel_i[bidx[4:3]];

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            time_q <= '0;
            tcmp   <= '1;
            tcmp_f <= 1'b0;
        end else begin
            time_q <= time_q + 32'd1;
            if (tcmp_wr) tcmp[bidx] <= bd;
            if (time_q == tcmp) tcmp_f <= 1'b1;
            if (tcmp_wr || (par_wr && page == 4'd0 && reg_sel == 2'd1 && dat_i[8]))
                tcmp_f <= 1'b0;
        end
    end

    always_ff @(posedge clk_i) begin
        if (stb_i && !ack_o && time_page && reg_sel == 2'd0) time_snap <= time_q;
    end

    assign irq_time = tcmp_f;
    assign q_o = !time_page ? dat_i[0] : reg_sel == 2'd0 ? time_snap[bidx] :
                 reg_sel == 2'd1 ? tcmp[bidx] : (!bidx[4] && bidx[3:0] < 5'(CH) && run[bidx[1:0]]);

    always_comb begin
        dat_o = 16'd0;
        if (page == 4'd0) begin
            case (reg_sel)
                2'd0:    dat_o = 16'(run);
                2'd1:    dat_o = 16'({tcmp_f, 4'(cap_f), 4'(wrap_f)});
                2'd2:    dat_o = {8'd0, reg_pre};
                default: dat_o = 16'd0;
            endcase
        end
        for (int i = 0; i < CH; i++) if (page == 4'(i + 1)) dat_o = {5'd0, cfg[i]};
    end

endmodule

`default_nettype wire

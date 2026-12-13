// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module dma #(
    parameter logic [3:0] OWN_IDX = 4'd13
) (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    output logic       m_req,
    output logic [3:0] m_idx,
    output logic       m_mem,
    input  logic       m_gnt,
    input  logic       m_err,
    output logic       m_tx_vld,
    output logic       m_tx,
    input  logic       m_rx_vld,
    input  logic       m_rx,

    input  logic [4:1] trig,
    output logic [1:0] irq
);

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, rbeat, d, q, rsp_end;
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
        .rsp_end(rsp_end),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (q)
    );

    // -- Register fields ------------------------------------------------------
    logic [31:0] src [2];
    logic [31:0] dst [2];
    logic [15:0] cnt [2];
    logic [ 1:0] en, sinc, dinc, ie, done, err, errw, algn;
    logic [ 2:0] tsel[2];
    logic [ 1:0] size[2];
    logic [ 1:0] busy;

    typedef enum logic [2:0] {
        ARB,
        CHK,
        RREQ,
        RTX,
        RRSP,
        WREQ,
        WTX,
        WRSP
    } state_t;
    state_t      state;
    logic        cur;
    logic        act;
    logic        last;
    logic [ 5:0] beat;
    logic [ 4:0] rc;
    logic        rot;
    logic        rot_rd;
    logic        cy, bw;
    logic        rot_inc;
    logic [ 1:0] f_lo;
    logic [ 1:0] f_sl;
    logic [31:0] buf_q;
    logic        sw_hold;

    always_comb begin
        for (int c = 0; c < 2; c++) busy[c] = en[c] || (act && cur == 1'(c));
    end

    // -- Register decoding ----------------------------------------------------
    wire        ch      = adr_i[5];
    wire [2:0]  reg_adr = adr_i[4:2];
    wire        reg_ok  = (adr_i[11:6] == '0);
    wire        bsel    = sel_i[bidx[4:3]];
    wire        is_ring = reg_ok && reg_adr <= 3'd2;
    wire        ring_rd_busy = stb_i && !we_i && is_ring && busy[ch];
    logic       ok_w;
    logic       en_w;

    wire acc_bit = (reg_adr == 3'd2) ? !bidx[4] : 1'b1;
    wire bus_rot_w = wbeat && is_ring && acc_bit && (bidx == 5'd0 ? !busy[ch] : ok_w);
    wire bus_rot_r = rbeat && is_ring && acc_bit;

    // -- Address checks -------------------------------------------------------
    wire [31:0] s_a = src[cur];
    wire [31:0] d_a = dst[cur];
    wire        s_mem = s_a[31] && !s_a[30];
    wire        d_mem = d_a[31] && !d_a[30];
    wire        s_reg = (s_a[31:16] == 16'h4000);
    wire        d_reg = (d_a[31:16] == 16'h4000);
    wire [3:0]  s_idx = s_mem ? s_a[27:24] : s_a[15:12];
    wire [3:0]  d_idx = d_mem ? d_a[27:24] : d_a[15:12];
    wire        s_ok  = (s_a[31:28] == 4'h8 || s_reg) && !(s_reg && s_idx == OWN_IDX);
    wire        d_ok  = (d_a[31:28] == 4'h8 || d_reg) && !(d_reg && d_idx == OWN_IDX);

    wire        sz_b  = size[cur][0];
    wire        sz_h  = size[cur] == 2'd2;
    wire [1:0]  inc_k = sz_b ? 2'd0 : sz_h ? 2'd1 : 2'd2;
    wire        s_mis = sz_h ? s_a[0] : !sz_b && s_a[1:0] != 2'd0;
    wire        d_mis = sz_h ? d_a[0] : !sz_b && d_a[1:0] != 2'd0;
    wire        s_bad = !s_ok || s_mis;
    wire        d_bad = !d_ok || d_mis;

    // -- Arbitration ----------------------------------------------------------
    logic [1:0] trig_ok, zero, rdy;
    always_comb begin
        for (int c = 0; c < 2; c++) begin
            case (tsel[c])
                3'd0:    trig_ok[c] = 1'b1;
                3'd1:    trig_ok[c] = trig[1];
                3'd2:    trig_ok[c] = trig[2];
                3'd3:    trig_ok[c] = trig[3];
                3'd4:    trig_ok[c] = trig[4];
                default: trig_ok[c] = 1'b0;
            endcase
            zero[c] = (cnt[c] == 16'd0);
            rdy[c]  = en[c] && (trig_ok[c] || zero[c]);
        end
    end
    wire arb_go = (state == ARB) && !rot && !sw_hold && !ring_rd_busy && rdy != 2'b00;
    wire pick   = rdy[!last] ? !last : last;

    // -- Bus requests ---------------------------------------------------------
    wire       rd_ph = (state == RTX || state == RRSP);
    logic      f_mem;
    wire [5:0] hlen  = f_mem ? 6'd27 : 6'd15;

    assign m_req    = (state == RREQ || state == WREQ);
    assign m_idx    = (state == RREQ) ? s_idx : d_idx;
    assign m_mem    = (state == RREQ) ? s_mem : d_mem;
    assign m_tx_vld = (state == RTX || state == WTX);
    wire [1:0] lane  = 2'(beat[1:0] - 2'd1);
    wire       sel_b = sz_b ? lane == f_lo : sz_h ? lane[1] == f_lo[1] : 1'b1;
    wire [1:0] shift = f_sl - f_lo;
    always_comb begin
        if (beat == 6'd0) m_tx = (state == WTX);
        else if (beat < 6'd5) m_tx = sel_b;
        else if (beat < hlen) m_tx = rd_ph ? s_a[0] : d_a[0];
        else m_tx = buf_q[{shift, 3'b000}];
    end

    // -- Rotation datapath ----------------------------------------------------
    wire rot_go  = m_tx_vld && beat == 6'd3;
    wire rot_on  = rot_go || rot;
    wire rot_k   = rot_go ? rd_ph : rot_rd;
    wire rot_s   = rot_on && rot_k;
    wire rot_d   = rot_on && !rot_k;
    wire rot_c   = rot_d && (rot_go || rc < 5'd16);
    wire inc_on  = rot_go ? (rd_ph ? sinc[cur] : dinc[cur]) : rot_inc;
    wire inj     = inc_on && (rot_go ? inc_k == 2'd0 : rc == {3'd0, inc_k});
    wire cy_in   = (!rot_go && cy) || inj;
    wire bw_in   = rot_go ? 1'b1 : bw;
    wire a_bit   = rot_k ? s_a[0] : d_a[0];
    wire c_bit   = cnt[cur][0];

    // -- Transfer engine ------------------------------------------------------
    always_ff @(posedge clk_i) begin
        for (int c = 0; c < 2; c++) begin
            if (rot_s && cur == 1'(c)) src[c] <= {src[c][0] ^ cy_in, src[c][31:1]};
            else if ((bus_rot_w || bus_rot_r) && ch == 1'(c) && reg_adr == 3'd0)
                src[c] <= {(bus_rot_w && bsel) ? d : src[c][0], src[c][31:1]};
            if (rot_d && cur == 1'(c)) dst[c] <= {dst[c][0] ^ cy_in, dst[c][31:1]};
            else if ((bus_rot_w || bus_rot_r) && ch == 1'(c) && reg_adr == 3'd1)
                dst[c] <= {(bus_rot_w && bsel) ? d : dst[c][0], dst[c][31:1]};
            if (rot_c && cur == 1'(c)) cnt[c] <= {cnt[c][0] ^ bw_in, cnt[c][15:1]};
            else if ((bus_rot_w || bus_rot_r) && ch == 1'(c) && reg_adr == 3'd2)
                cnt[c] <= {(bus_rot_w && bsel) ? d : cnt[c][0], cnt[c][15:1]};
        end
        if (state == RRSP && m_rx_vld) buf_q <= {m_rx, buf_q[31:1]};
        else if (state == WTX && beat >= hlen) buf_q <= {buf_q[0], buf_q[31:1]};
    end

    // -- Register read --------------------------------------------------------
    logic [8:0] rd;
    always_comb begin
        case (reg_adr)
            3'd3:    rd = {size[ch], ie[ch], tsel[ch], dinc[ch], sinc[ch], en[ch]};
            3'd4:    rd = {4'd0, algn[ch], errw[ch], err[ch], done[ch], busy[ch]};
            default: rd = '0;
        endcase
    end
    always_comb begin
        if (!reg_ok) q = 1'b0;
        else if (is_ring) begin
            if (!acc_bit) q = 1'b0;
            else case (reg_adr)
                3'd0:    q = src[ch][0];
                3'd1:    q = dst[ch][0];
                default: q = cnt[ch][0];
            endcase
        end else q = bidx < 5'd9 && rd[bidx[3:0]];
    end

    // -- Register writes ------------------------------------------------------
    wire wr = wbeat && bsel && reg_ok;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            ack_o   <= 1'b0;
            ok_w    <= 1'b0;
            en_w    <= 1'b0;
            sw_hold <= 1'b0;
            en      <= '0;
            sinc    <= '0;
            dinc    <= '0;
            ie      <= '0;
            done    <= '0;
            err     <= '0;
            errw    <= '0;
            algn    <= '0;
            tsel[0] <= '0;
            tsel[1] <= '0;
            size[0] <= '0;
            size[1] <= '0;
            state   <= ARB;
            cur     <= 1'b0;
            act     <= 1'b0;
            last    <= 1'b1;
            beat    <= '0;
            rc      <= '0;
            rot     <= 1'b0;
            rot_rd  <= 1'b0;
            f_mem   <= 1'b0;
            f_lo    <= '0;
            f_sl    <= '0;
            rot_inc <= 1'b0;
            cy      <= 1'b0;
            bw      <= 1'b0;
        end else begin
            ack_o <= stb_i && !ack_o && (!ring_rd_busy || (state == ARB && !rot));
            if (ring_rd_busy && !ack_o && state == ARB && !rot) sw_hold <= 1'b1;
            if (rsp_end) sw_hold <= 1'b0;

            if (wbeat && bidx == 5'd0) ok_w <= !busy[ch];
            if (wr) begin
                case (reg_adr)
                    3'd3: case (bidx)
                        5'd0: en_w <= d;
                        5'd1: sinc[ch] <= d;
                        5'd2: dinc[ch] <= d;
                        5'd3: tsel[ch][0] <= d;
                        5'd4: tsel[ch][1] <= d;
                        5'd5: tsel[ch][2] <= d;
                        5'd6: ie[ch] <= d;
                        5'd7: size[ch][0] <= d;
                        5'd8: size[ch][1] <= d;
                        default: ;
                    endcase
                    3'd4: begin
                        if (bidx == 5'd1 && d) done[ch] <= 1'b0;
                        if (bidx == 5'd2 && d) begin
                            err[ch]  <= 1'b0;
                            algn[ch] <= 1'b0;
                        end
                    end
                    default: ;
                endcase
            end

            if (stb_i && !ack_o && we_i && reg_ok && reg_adr == 3'd3 && sel_i[0]) begin
                en[ch] <= en_w;
                if (en_w) begin
                    done[ch] <= 1'b0;
                    err[ch]  <= 1'b0;
                    errw[ch] <= 1'b0;
                    algn[ch] <= 1'b0;
                end
            end

            if (rot_on) begin
                rot    <= (rot_go || rc != 5'd31);
                rot_rd <= rot_k;
                rot_inc <= inc_on;
                rc  <= rot_go ? 5'd1 : rc + 5'd1;
                cy  <= a_bit & cy_in;
                bw  <= !c_bit & bw_in;
            end

            case (state)
                ARB:
                if (arb_go) begin
                    cur   <= pick;
                    last  <= pick;
                    act   <= 1'b1;
                    state <= CHK;
                end
                CHK: begin
                    if (zero[cur]) begin
                        done[cur] <= 1'b1;
                        en[cur]   <= 1'b0;
                        act       <= 1'b0;
                        state     <= ARB;
                    end else if (s_bad || d_bad) begin
                        err[cur]  <= 1'b1;
                        errw[cur] <= !s_bad;
                        algn[cur] <= s_bad ? s_mis : d_mis;
                        en[cur]   <= 1'b0;
                        act       <= 1'b0;
                        state     <= ARB;
                    end else state <= RREQ;
                end
                RREQ, WREQ:
                if (m_gnt) begin
                    beat  <= '0;
                    f_mem <= m_mem;
                    f_lo  <= (state == RREQ) ? s_a[1:0] : d_a[1:0];
                    if (state == RREQ) f_sl <= s_a[1:0];
                    if (state == RREQ) state <= RTX;
                    else state <= WTX;
                end else if (m_err) begin
                    err[cur]  <= 1'b1;
                    errw[cur] <= (state == WREQ);
                    en[cur]   <= 1'b0;
                    act       <= 1'b0;
                    state     <= ARB;
                end
                RTX, WTX:
                if (beat == ((state == WTX) ? hlen + 6'd31 : hlen - 6'd1)) begin
                    beat  <= '0;
                    if (state == RTX) state <= RRSP;
                    else state <= WRSP;
                end else beat <= beat + 6'd1;
                RRSP:
                if (m_rx_vld) beat <= beat + 6'd1;
                else if (beat != 6'd0) begin
                    if (beat == 6'd32) state <= WREQ;
                    else begin
                        err[cur]  <= 1'b1;
                        errw[cur] <= 1'b0;
                        en[cur]   <= 1'b0;
                        act       <= 1'b0;
                        state     <= ARB;
                    end
                end
                default:
                if (m_rx_vld) begin
                    if (m_rx) begin
                        err[cur]  <= 1'b1;
                        errw[cur] <= 1'b1;
                        en[cur]   <= 1'b0;
                    end
                    act   <= 1'b0;
                    state <= ARB;
                end
            endcase
        end
    end

    // -- Interrupts -----------------------------------------------------------
    assign irq = ie & (done | err);

    logic _unused;
    assign _unused = &{1'b0, adr_i[1:0], s_a[23:16], s_a[11:2], d_a[23:16], d_a[11:2]};

endmodule

`default_nettype wire

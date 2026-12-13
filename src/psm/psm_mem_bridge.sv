// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module psm_mem_bridge (
    input logic clk,
    input logic rst_n,

    input  logic reg_rx_vld,
    input  logic reg_rx,
    output logic reg_tx_vld,
    output logic reg_tx,

    input  logic mem_rx_vld,
    input  logic mem_rx,
    output logic mem_tx_vld,
    output logic mem_tx,

    output logic        txs_valid,
    output logic [31:0] txs_data,
    input  logic        txs_ready,
    input  logic        rxs_valid,
    input  logic [31:0] rxs_data,
    output logic        rxs_ready
);

    localparam logic [2:0] T_CMD = 3'd5;
    localparam logic [3:0] T_REL = 4'd7;

    // -- Register port --------------------------------------------------------
    logic        r_stb, r_we, r_wbeat, r_d, r_ack, r_err;
    logic [11:0] r_adr;
    logic [ 4:0] r_bidx;
    logic [31:0] r_buf, r_rdata;

    sbus_port #(.AW(10), .DW(32)) u_reg_port (
        .clk, .rst_n,
        .rx_vld(reg_rx_vld), .rx(reg_rx), .tx_vld(reg_tx_vld), .tx(reg_tx),
        .stb(r_stb), .we(r_we), .sel(), .adr(r_adr), .wbeat(r_wbeat), .d(r_d),
        .rbeat(), .bidx(r_bidx), .rsp_end(), .ack(r_ack), .err(r_err), .q(r_buf[r_bidx])
    );

    always_ff @(posedge clk) begin
        if (r_wbeat) r_buf[r_bidx] <= r_d;
        if (r_stb && r_ack && !r_we) r_buf <= r_rdata;
    end

    // -- Memory port ----------------------------------------------------------
    logic        m_stb, m_we, m_wbeat, m_d, m_ack, m_err;
    logic [ 3:0] m_sel;
    logic [23:0] m_adr;
    logic [ 4:0] m_bidx;
    logic [31:0] m_buf, m_rdata;

    sbus_port #(.AW(22), .DW(32)) u_mem_port (
        .clk, .rst_n,
        .rx_vld(mem_rx_vld), .rx(mem_rx), .tx_vld(mem_tx_vld), .tx(mem_tx),
        .stb(m_stb), .we(m_we), .sel(m_sel), .adr(m_adr), .wbeat(m_wbeat), .d(m_d),
        .rbeat(), .bidx(m_bidx), .rsp_end(), .ack(m_ack), .err(m_err), .q(m_buf[m_bidx])
    );

    always_ff @(posedge clk) begin
        if (m_wbeat) m_buf[m_bidx] <= m_d;
        if (m_stb && m_ack && !m_we) m_buf <= m_rdata;
    end

    // -- Bridge registers -----------------------------------------------------
    logic        en, seq_en, timeout_f, busy;
    logic [ 1:0] page;
    logic [15:0] timeout_q, cs_max;
    logic [31:0] cmd_data, rsp;

    wire [2:0] r_reg   = r_adr[4:2];
    wire       r_hi    = |r_adr[11:5];
    wire       r_cmd   = r_stb && r_we && !r_hi && r_reg == 3'd5;

    always_comb begin
        r_rdata = '0;
        if (!r_hi) begin
            unique case (r_reg)
                3'd0: r_rdata = {28'd0, page, seq_en, en};
                3'd1: r_rdata = {30'd0, busy, timeout_f};
                3'd2: r_rdata = {16'd0, timeout_q};
                3'd3: r_rdata = {16'd0, cs_max};
                3'd4: r_rdata = cmd_data;
                3'd6: r_rdata = rsp;
                default: r_rdata = '0;
            endcase
        end
    end

    // -- State machine --------------------------------------------------------
    typedef enum logic [2:0] {IDLE, HDR, DATA, RSP, REL} state_t;
    state_t      st;
    logic        is_cmd, is_wr, hold;
    logic [31:0] hdr_q, data_q;
    logic [16:0] wait_cnt;
    logic        abort, done;

    assign busy = st != IDLE;

    // -- Byte lane selection --------------------------------------------------
    logic [ 1:0] k;
    logic [ 2:0] n;
    logic [23:0] start;
    always_comb begin
        k = 2'd0;
        for (int b = 3; b >= 0; b--) if (m_sel[b]) k = 2'(b);
        n = 3'(m_sel[0]) + 3'(m_sel[1]) + 3'(m_sel[2]) + 3'(m_sel[3]);
        if (!m_we) begin
            k = 2'd0;
            n = 3'd4;
        end
        start = {m_adr[23:2], k};
    end

    // -- Sequential detect ----------------------------------------------------
    logic        run_v, run_we;
    logic [23:0] run_nxt;
    logic [15:0] run_age;
    logic        page_start, seq;

    always_comb begin
        unique case (page)
            2'd1:    page_start = start[7:0] == 8'd0;
            2'd2:    page_start = start[9:0] == 10'd0;
            2'd3:    page_start = start[11:0] == 12'd0;
            default: page_start = 1'b0;
        endcase
        seq = seq_en && run_v && run_we == m_we && start == run_nxt && !page_start &&
              (cs_max == 16'd0 || run_age < cs_max);
    end

    // -- Data helpers ---------------------------------------------------------
    logic [31:0] wsh;
    assign wsh = m_buf >> {k, 3'b000};

    function automatic logic [31:0] bswap(input logic [31:0] v);
        return {v[7:0], v[15:8], v[23:16], v[31:24]};
    endfunction

    // -- Handshakes -----------------------------------------------------------
    wire mem_go = m_stb && st == IDLE;
    wire cmd_go = r_cmd && st == IDLE && !m_stb;

    assign txs_valid = st == HDR || st == DATA || st == REL;
    assign txs_data  = st == HDR ? hdr_q : st == REL ? {T_REL, 28'd0} : data_q;
    assign rxs_ready = st == RSP || !en;

    assign abort = busy && wait_cnt[15:0] == timeout_q && (timeout_q != 16'd0 || wait_cnt[16]);
    assign done  = (st == DATA && txs_ready && !is_cmd) ||
                   (st == RSP && rxs_valid && (!is_cmd || hold)) ||
                   (st == REL && txs_ready) || abort;

    assign m_ack = m_stb && ((st == IDLE && (!en || (m_we && m_sel == 4'd0))) ||
                             (busy && !is_cmd && done));
    assign m_rdata = (st == RSP && rxs_valid && !abort) ? bswap(rxs_data) : 32'hFFFF_FFFF;
    assign r_ack = r_stb && (!r_cmd || (st == IDLE && !en) || (busy && is_cmd && done));
    assign m_err = (st == IDLE && !en && !(m_we && m_sel == 4'd0)) || abort;
    assign r_err = r_cmd && ((st == IDLE && !en) || abort);

    // -- State update ---------------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            en        <= 1'b0;
            seq_en    <= 1'b0;
            page      <= 2'd0;
            timeout_f <= 1'b0;
            timeout_q <= 16'd1024;
            cs_max    <= 16'd0;
            cmd_data  <= '0;
            rsp       <= '0;
            st        <= IDLE;
            is_cmd    <= 1'b0;
            is_wr     <= 1'b0;
            hold      <= 1'b0;
            hdr_q     <= '0;
            data_q    <= '0;
            wait_cnt  <= '0;
            run_v     <= 1'b0;
            run_we    <= 1'b0;
            run_nxt   <= '0;
            run_age   <= '0;
        end else begin
            if (r_stb && r_we && r_ack && !r_hi) begin
                unique case (r_reg)
                    3'd0: {page, seq_en, en} <= r_buf[3:0];
                    3'd1: if (r_buf[0]) timeout_f <= 1'b0;
                    3'd2: timeout_q <= r_buf[15:0];
                    3'd3: cs_max <= r_buf[15:0];
                    3'd4: cmd_data <= r_buf;
                    default: ;
                endcase
            end

            if (run_v && run_age != 16'hFFFF) run_age <= run_age + 16'd1;
            wait_cnt <= busy ? wait_cnt + 17'd1 : 17'd0;

            unique case (st)
                IDLE: begin
                    if (mem_go && en && !(m_we && m_sel == 4'd0)) begin
                        st     <= HDR;
                        is_cmd <= 1'b0;
                        is_wr  <= m_we;
                        hdr_q  <= {seq, m_we ? n : 3'd0, start, 4'b0000};
                        data_q <= bswap(wsh);
                        run_v  <= 1'b1;
                        run_we <= m_we;
                        run_nxt <= start + 24'(n);
                        if (!seq) run_age <= '0;
                    end else if (cmd_go && en) begin
                        st     <= HDR;
                        is_cmd <= 1'b1;
                        is_wr  <= 1'b1;
                        hold   <= r_buf[16];
                        hdr_q  <= {r_buf[17], T_CMD, 4'b0000, r_buf[7:0], r_buf[15:8], 8'd0};
                        data_q <= cmd_data;
                        run_v  <= 1'b0;
                    end else if (cmd_go) begin
                        rsp <= 32'hFFFF_FFFF;
                    end
                end
                HDR:  if (txs_ready) begin
                    if (is_wr) st <= DATA;
                    else st <= RSP;
                end
                DATA: if (txs_ready) begin
                    if (is_cmd) st <= RSP;
                    else st <= IDLE;
                end
                RSP:  if (rxs_valid) begin
                    if (is_cmd && !hold) st <= REL;
                    else st <= IDLE;
                    if (is_cmd) rsp <= rxs_data;
                end
                REL:  if (txs_ready) st <= IDLE;
                default: st <= IDLE;
            endcase

            if (abort) begin
                st        <= IDLE;
                en        <= 1'b0;
                timeout_f <= 1'b1;
                run_v     <= 1'b0;
                if (is_cmd) rsp <= 32'hFFFF_FFFF;
            end
        end
    end

endmodule

`default_nettype wire

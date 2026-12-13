// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module dbg_sba (
    input wire clk,
    input wire rst_n,

    input  wire         dmi_req,
    input  wire  [ 6:0] req_addr,
    input  wire  [31:0] req_data,
    input  wire  [ 1:0] req_op,
    input  wire         dmactive,
    input  wire         deact,
    output logic        hit,
    output logic [31:0] rdata,

    input wire sys_rst_n,

    output logic       m_req,
    output logic [3:0] m_idx,
    output logic       m_mem,
    input  wire        m_gnt,
    input  wire        m_err,
    output logic       m_tx_vld,
    output logic       m_tx,
    input  wire        m_rx_vld,
    input  wire        m_rx
);

    // -- Register map ---------------------------------------------------------
    localparam logic [6:0] A_SBCS = 7'h38, A_SBADDRESS0 = 7'h39, A_SBDATA0 = 7'h3c;

    localparam logic [2:0] E_NONE = 3'd0, E_ADDR = 3'd2, E_ALIGN = 3'd3, E_SIZE = 3'd4,
                           E_OTHER = 3'd7;

    typedef enum logic [2:0] {
        S_IDLE,
        S_REQ,
        S_TX,
        S_RSP,
        S_ALIGN
    } state_t;
    state_t state;

    // -- Control registers ----------------------------------------------------
    logic        busyerror, readonaddr, autoinc, readondata;
    logic [ 2:0] access, sberror;
    logic        we;
    logic [ 5:0] cnt;
    logic [31:0] addr;
    logic [31:0] data;

    // -- Register decode ------------------------------------------------------
    wire busy = (state != S_IDLE);

    assign hit = (req_addr == A_SBCS) || (req_addr == A_SBADDRESS0) || (req_addr == A_SBDATA0);

    wire [31:0] sbcs = {3'd1, 6'd0, busyerror, busy, readonaddr, access, autoinc, readondata,
                        sberror, 7'd32, 5'b00111};

    wire acc     = dmi_req && dmactive;
    wire wr      = acc && req_op == 2'd2;
    wire rd      = acc && req_op == 2'd1;
    wire wr_cs   = wr && req_addr == A_SBCS;
    wire wr_addr = wr && req_addr == A_SBADDRESS0;
    wire wr_data = wr && req_addr == A_SBDATA0;
    wire rd_data = rd && req_addr == A_SBDATA0;
    wire ok      = sberror == E_NONE && !busyerror;

    wire go_rd = !busy && ok && ((wr_addr && readonaddr) || (rd_data && readondata));
    wire go_wr = !busy && ok && wr_data;
    wire go    = go_rd || go_wr;

    wire [31:0] a_new = wr_addr ? req_data : addr;
    wire        reg_win = (a_new[31:16] == 16'h4000);
    wire        mem_win = (a_new[31:28] == 4'h8);
    logic [2:0] chk;
    always_comb begin
        if (access > 3'd2) chk = E_SIZE;
        else if ((access == 3'd1 && a_new[0]) || (access == 3'd2 && a_new[1:0] != 2'b00))
            chk = E_ALIGN;
        else if (!reg_win && !mem_win) chk = E_ADDR;
        else if (!sys_rst_n) chk = E_OTHER;
        else chk = E_NONE;
    end

    logic _unused;
    assign _unused = &{1'b0, a_new[15:2]};

    // -- Register readback ----------------------------------------------------
    always_ff @(posedge clk) begin
        if (dmi_req) begin
            case (req_addr)
                A_SBCS:       rdata <= sbcs;
                A_SBADDRESS0: rdata <= addr;
                default:      rdata <= data;
            endcase
        end
    end

    // -- SBUS request ---------------------------------------------------------
    assign m_mem = addr[31] && !addr[30];
    assign m_idx = m_mem ? addr[27:24] : addr[15:12];
    assign m_req = (state == S_REQ);
    assign m_tx_vld = (state == S_TX);

    logic [3:0] sel;
    always_comb begin
        case (access[1:0])
            2'd0:    sel = 4'b0001 << addr[1:0];
            2'd1:    sel = addr[1] ? 4'b1100 : 4'b0011;
            default: sel = 4'b1111;
        endcase
        if (!we) sel = 4'b1111;
    end

    wire [26:0] hdr = {addr[23:2], sel, we};
    wire [ 5:0] hlen = m_mem ? 6'd27 : 6'd15;
    wire        dat_ph = (cnt >= hlen);
    assign m_tx = m_tx_vld && (dat_ph ? data[0] : hdr[cnt[4:0]]);

    // -- Data alignment -------------------------------------------------------
    wire [1:0] lane = (access[1:0] == 2'd0) ? addr[1:0] :
                      (access[1:0] == 2'd1) ? {addr[1], 1'b0} : 2'd0;
    wire [5:0] rot_last = {1'b0, lane, 3'b000} - 6'd1;

    logic [31:0] data_rep;
    always_comb begin
        case (access[1:0])
            2'd0:    data_rep = {4{data[7:0]}};
            2'd1:    data_rep = {2{data[15:0]}};
            default: data_rep = data;
        endcase
    end

    wire [31:0] addr_inc = addr + (32'd1 << access[1:0]);

    // -- Completion logic -----------------------------------------------------
    logic done;
    logic fail;
    logic [2:0] fail_err;

    always_comb begin
        done = 1'b0;
        fail = 1'b0;
        fail_err = E_OTHER;
        if ((state == S_REQ || state == S_TX || state == S_RSP) && !sys_rst_n) begin
            fail = 1'b1;
        end else begin
            case (state)
                S_REQ: if (!m_gnt && m_err) begin
                    fail = 1'b1;
                    fail_err = E_ADDR;
                end
                S_RSP:
                if (m_rx_vld) begin
                    if (we) begin
                        if (m_rx) fail = 1'b1;
                        else done = 1'b1;
                    end else if (cnt == 6'd31 && lane == 2'd0) done = 1'b1;
                end else if (cnt != 6'd0) begin
                    fail = 1'b1;
                end
                S_ALIGN: if (cnt == rot_last) done = 1'b1;
                default: ;
            endcase
        end
    end

    // -- State machine --------------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            busyerror  <= 1'b0;
            readonaddr <= 1'b0;
            access     <= 3'd2;
            autoinc    <= 1'b0;
            readondata <= 1'b0;
            sberror    <= E_NONE;
            state      <= S_IDLE;
            we         <= 1'b0;
            cnt        <= '0;
        end else begin
            if (deact) begin
                busyerror  <= 1'b0;
                readonaddr <= 1'b0;
                access     <= 3'd2;
                autoinc    <= 1'b0;
                readondata <= 1'b0;
                sberror    <= E_NONE;
            end
            if (wr_cs) begin
                readonaddr <= req_data[20];
                access     <= req_data[19:17];
                autoinc    <= req_data[16];
                readondata <= req_data[15];
                if (req_data[22]) busyerror <= 1'b0;
                sberror <= sberror & ~req_data[14:12];
            end
            if (busy && (wr_addr || wr_data || rd_data)) busyerror <= 1'b1;

            if (go) begin
                if (chk != E_NONE) begin
                    sberror <= chk;
                end else begin
                    we    <= go_wr;
                    state <= S_REQ;
                end
            end

            if (done || fail) state <= S_IDLE;
            if (fail) sberror <= fail_err;

            case (state)
                S_REQ: if (m_gnt) begin
                    cnt   <= '0;
                    state <= S_TX;
                end
                S_TX:
                if (cnt == (we ? hlen + 6'd31 : hlen - 6'd1)) begin
                    cnt   <= '0;
                    state <= S_RSP;
                end else begin
                    cnt <= cnt + 6'd1;
                end
                S_RSP:
                if (m_rx_vld) begin
                    cnt <= cnt + 6'd1;
                    if (!we && cnt == 6'd31 && lane != 2'd0) begin
                        cnt   <= '0;
                        state <= S_ALIGN;
                    end
                end
                S_ALIGN: cnt <= cnt + 6'd1;
                default: ;
            endcase
            if (done || fail) state <= S_IDLE;
        end
    end

    // -- Address and data update ----------------------------------------------
    always_ff @(posedge clk) begin
        if (deact) begin
            addr <= '0;
            data <= '0;
        end
        if (wr_addr && !busy) addr <= req_data;
        if (wr_data && !busy) data <= req_data;

        if (done && autoinc) addr <= addr_inc;

        case (state)
            S_REQ: if (we) data <= data_rep;
            S_TX: if (dat_ph) data <= {data[0], data[31:1]};
            S_RSP: if (m_rx_vld && !we) data <= {m_rx, data[31:1]};
            S_ALIGN: data <= {data[0], data[31:1]};
            default: ;
        endcase
    end

endmodule

`default_nettype wire

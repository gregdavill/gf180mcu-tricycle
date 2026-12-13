// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module sbus_master (
    input wire clk,
    input wire rst_n,

    input  wire  [31:0] wb_adr,
    input  wire  [ 3:0] wb_sel,
    input  wire         wb_we,
    input  wire         wb_stb,
    input  wire         ifetch,
    output logic        wb_ack,
    output logic [31:0] rdt,
    output logic        idle,
    output logic        wb_err,
    output logic        sh,
    output logic        sd,
    input  wire         sq,

    output logic       req,
    output logic [3:0] idx,
    output logic       mem,
    output logic       loc,
    input  wire        gnt,
    input  wire        err,
    output logic       tx_vld,
    output logic       tx,
    input  wire        rx_vld,
    input  wire        rx
);

    // -- State and counters ---------------------------------------------------
    typedef enum logic [2:0] {
        IDLE,
        REQ,
        TX,
        RSP,
        ACK,
        ERR
    } state_t;
    state_t state;

    logic [5:0] cnt;
    logic       fetch;

    // -- Address decode -------------------------------------------------------
    wire reg_win = (wb_adr[31:16] == 16'h4000);
    wire mem_win = (wb_adr[31:28] == 4'h8);
    wire loc_win = (wb_adr[31:12] == 20'hC0000);
    wire on_bus = reg_win || mem_win || (loc_win && !ifetch);

    assign mem = wb_adr[31] && !wb_adr[30];
    assign loc = wb_adr[31] && wb_adr[30];
    assign idx = mem ? wb_adr[27:24] : wb_adr[15:12];
    assign req = (state == REQ);
    assign tx_vld = (state == TX);
    assign wb_ack = (state == ACK);
    assign wb_err = (state == ERR);
    assign idle = (state == IDLE);

    // -- Serial transmit and receive ------------------------------------------
    wire [26:0] hdr = {wb_adr[23:2], wb_sel, wb_we};
    wire [ 5:0] hlen = mem ? 6'd27 : 6'd15;
    wire        dat_ph = (cnt >= hlen);
    assign tx = tx_vld && (dat_ph ? sq : hdr[cnt[4:0]]);

    wire beat_in = (state == RSP) && rx_vld;
    assign sh = (tx_vld && dat_ph) || (beat_in && !wb_we && !fetch);

    always_ff @(posedge clk) begin
        if (beat_in && fetch) rdt <= {rx, rdt[31:1]};
    end
    assign sd = rx;

    // -- Transaction state machine --------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            cnt   <= '0;
            fetch <= 1'b0;
        end else begin
            case (state)
                IDLE:
                if (wb_stb) begin
                    cnt   <= '0;
                    fetch <= ifetch;
                    if (on_bus) state <= REQ;
                    else state <= ERR;
                end
                REQ:
                if (gnt) state <= TX;
                else if (err) state <= ERR;
                TX:
                if (cnt == (wb_we ? hlen + 6'd31 : hlen - 6'd1)) begin
                    cnt   <= '0;
                    state <= RSP;
                end else begin
                    cnt <= cnt + 1'b1;
                end
                RSP:
                if (beat_in) begin
                    if (wb_we && rx) state <= ERR;
                    else if (wb_we || cnt == 6'd31) state <= ACK;
                    cnt <= cnt + 1'b1;
                end else if (cnt != 6'd0) begin
                    state <= ERR;
                end
                default: state <= IDLE;
            endcase
        end
    end

endmodule

`default_nettype wire

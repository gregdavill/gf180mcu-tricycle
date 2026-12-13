// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module uart (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,
    input  logic dbg,

    output logic txd,
    input  logic rxd,
    output logic irq_rx,
    output logic irq_tx,
    output logic rxv,
    output logic txe
);

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, d, q, rsp_end;
    logic [ 3:0] sel_i;
    logic [11:0] adr_i;
    logic [ 4:0] bidx;

    sbus_port #(
        .AW(10),
        .DW(16)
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
        .rbeat  (),
        .bidx   (bidx),
        .rsp_end(rsp_end),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (q)
    );

    // -- Register fields ------------------------------------------------------
    logic [15:0] div;
    logic        txie, rxie;
    logic [ 7:0] tx_hold, rx_data;
    logic        ovr;
    logic        dat_ok;
    logic        tx_run, rx_run;

    // -- Register decoding ----------------------------------------------------
    wire [1:0] reg_adr = adr_i[3:2];
    wire       reg_ok = (adr_i[11:4] == '0);
    wire       bsel = sel_i[bidx[4:3]];
    wire       wr = wbeat && bsel && reg_ok;
    wire       is_data = reg_ok && reg_adr == 2'd0;

    logic tx_load;
    assign tx_load = !tx_run && !txe;

    logic rx_done;

    // -- Register writes ------------------------------------------------------
    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            ack_o  <= 1'b0;
            div    <= 16'h1B20;
            txie   <= 1'b0;
            rxie   <= 1'b0;
            txe    <= 1'b1;
            rxv    <= 1'b0;
            ovr    <= 1'b0;
            dat_ok <= 1'b0;
        end else begin
            ack_o <= stb_i && !ack_o;
            if (wr) begin
                case (reg_adr)
                    2'd0: if (bidx == 5'd0) dat_ok <= txe;
                    2'd1: if (bidx == 5'd3 && d) ovr <= 1'b0;
                    2'd2: begin
                        if (bidx == 5'd0) txie <= d;
                        if (bidx == 5'd1) rxie <= d;
                    end
                    default: if (bidx[4] == 1'b0) div[bidx[3:0]] <= d;
                endcase
            end
            if (tx_load) txe <= 1'b1;
            if (stb_i && !ack_o && we_i && is_data && dat_ok) txe <= 1'b0;
            if (rsp_end && !we_i && is_data && !dbg) rxv <= 1'b0;
            if (rx_done) begin
                if (rxv) ovr <= 1'b1;
                else rxv <= 1'b1;
            end
        end
    end

    always_ff @(posedge clk_i) begin
        if (wr && reg_adr == 2'd0 && bidx[4:3] == 2'd0 && (bidx == 5'd0 ? txe : dat_ok))
            tx_hold[bidx[2:0]] <= d;
    end

    // -- Register read --------------------------------------------------------
    logic [15:0] rd;
    always_comb begin
        case (reg_adr)
            2'd0:    rd = {8'd0, rx_data};
            2'd1:    rd = {12'd0, ovr, rxv, tx_run || !txe, txe};
            2'd2:    rd = {14'd0, rxie, txie};
            default: rd = div;
        endcase
    end
    assign q = reg_ok && !bidx[4] && rd[bidx[3:0]];

    assign irq_tx = txie && txe;
    assign irq_rx = rxie && (rxv || ovr);

    // -- Baud generator -------------------------------------------------------
    logic [11:0] tx_cnt, rx_cnt;
    logic [ 3:0] tx_acc, rx_acc;
    logic        tx_xtra, rx_xtra;
    logic        tx_tick, rx_tick;
    logic        rx_start;

    wire [4:0] tx_sum = {1'b0, tx_acc} + {1'b0, div[3:0]};
    wire [4:0] rx_sum = {1'b0, rx_acc} + {1'b0, div[3:0]};
    wire tx_end = (tx_cnt == 12'd1);
    wire rx_end = (rx_cnt == 12'd1);
    assign tx_tick = tx_run && tx_end && !(tx_sum[4] && !tx_xtra);
    assign rx_tick = rx_run && rx_end && !(rx_sum[4] && !rx_xtra);

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            tx_cnt  <= '0;
            tx_acc  <= '0;
            tx_xtra <= 1'b0;
            rx_cnt  <= '0;
            rx_acc  <= '0;
            rx_xtra <= 1'b0;
        end else begin
            if (tx_load) begin
                tx_cnt  <= div[15:4];
                tx_acc  <= '0;
                tx_xtra <= 1'b0;
            end else if (tx_run) begin
                if (!tx_end) tx_cnt <= tx_cnt - 12'd1;
                else if (!tx_tick) tx_xtra <= 1'b1;
                else begin
                    tx_cnt  <= div[15:4];
                    tx_acc  <= tx_sum[3:0];
                    tx_xtra <= 1'b0;
                end
            end
            if (rx_start) begin
                rx_cnt  <= {1'b0, div[15:5]};
                rx_acc  <= '0;
                rx_xtra <= 1'b0;
            end else if (rx_run) begin
                if (!rx_end) rx_cnt <= rx_cnt - 12'd1;
                else if (!rx_tick) rx_xtra <= 1'b1;
                else begin
                    rx_cnt  <= div[15:4];
                    rx_acc  <= rx_sum[3:0];
                    rx_xtra <= 1'b0;
                end
            end
        end
    end

    // -- Transmitter ----------------------------------------------------------
    logic [7:0] tx_sr;
    logic [3:0] tx_bits;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            tx_run  <= 1'b0;
            txd     <= 1'b1;
            tx_bits <= '0;
        end else if (tx_load) begin
            tx_run  <= 1'b1;
            txd     <= 1'b0;
            tx_bits <= 4'd9;
        end else if (tx_tick) begin
            if (tx_bits != 4'd0) begin
                txd     <= tx_sr[0];
                tx_bits <= tx_bits - 4'd1;
            end else begin
                tx_run <= 1'b0;
            end
        end
    end

    always_ff @(posedge clk_i) begin
        if (tx_load) tx_sr <= tx_hold;
        else if (tx_tick) tx_sr <= {1'b1, tx_sr[7:1]};
    end

    // -- Receiver -------------------------------------------------------------
    logic [1:0] rx_sync;
    logic [7:0] rx_sr;
    logic [3:0] rx_bits;
    wire        rx_in = rx_sync[1];

    assign rx_start = !rx_run && !rx_in;
    assign rx_done  = rx_tick && rx_bits == 4'd0 && rx_in;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            rx_sync <= 2'b11;
            rx_run  <= 1'b0;
            rx_bits <= '0;
        end else begin
            rx_sync <= {rx_sync[0], rxd};
            if (rx_start) begin
                rx_run  <= 1'b1;
                rx_bits <= 4'd9;
            end else if (rx_tick) begin
                if ((rx_bits == 4'd9 && rx_in) || rx_bits == 4'd0) rx_run <= 1'b0;
                rx_bits <= rx_bits - 4'd1;
            end
        end
    end

    always_ff @(posedge clk_i) begin
        if (rx_tick && rx_bits != 4'd9 && rx_bits != 4'd0) rx_sr <= {rx_in, rx_sr[7:1]};
        if (rx_done && !rxv) rx_data <= rx_sr;
    end

    logic _unused;
    assign _unused = &{1'b0, adr_i[1:0]};

endmodule

`default_nettype wire

// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module spi (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    output logic sck,
    output logic mosi,
    output logic cs_n,
    input  logic miso,
    output logic irq,
    output logic busy
);

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, rbeat, d, q, rsp_end;
    logic [ 3:0] sel_i;
    logic [11:0] adr_i;
    logic [ 4:0] bidx;

    sbus_port #(
        .AW(10),
        .DW(8)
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
    logic       cpol, cpha, csr, autocs, ie, done;
    logic [7:0] div;
    logic [7:0] sr, rxd;
    logic       dat_ok;

    wire [1:0] reg_adr = adr_i[3:2];
    wire       reg_ok = (adr_i[11:4] == '0);
    wire       wr = wbeat && sel_i[0] && reg_ok;
    wire       is_data = reg_ok && reg_adr == 2'd0;
    wire       start = stb_i && !ack_o && we_i && is_data && dat_ok && sel_i[0];

    // -- Transfer engine ------------------------------------------------------
    logic [7:0] hc;
    logic [4:0] n;
    logic       sck_q;
    logic [1:0] cap_d;
    logic       fin;

    wire tick = busy && !fin && hc == 8'd0;
    wire launch = tick && (cpha ? (!n[0] && n != 5'd0) : n[0]);

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            ack_o  <= 1'b0;
            cpol   <= 1'b0;
            cpha   <= 1'b0;
            csr    <= 1'b0;
            autocs <= 1'b0;
            ie     <= 1'b0;
            div    <= 8'h18;
            done   <= 1'b0;
            dat_ok <= 1'b0;
            busy   <= 1'b0;
            hc     <= '0;
            n      <= '0;
            sck_q  <= 1'b0;
            cap_d  <= '0;
            fin    <= 1'b0;
        end else begin
            ack_o <= stb_i && !ack_o;
            if (wr) begin
                case (reg_adr)
                    2'd0: if (bidx == 5'd0) dat_ok <= !busy;
                    2'd1: if (bidx == 5'd1 && d) done <= 1'b0;
                    2'd2: case (bidx)
                        5'd0: cpol <= d;
                        5'd1: cpha <= d;
                        5'd2: csr <= d;
                        5'd3: autocs <= d;
                        5'd4: ie <= d;
                        default: ;
                    endcase
                    default: div[bidx[2:0]] <= d;
                endcase
            end
            cap_d <= {cap_d[0], launch};
            if (start) begin
                busy <= 1'b1;
                done <= 1'b0;
                hc   <= div;
                n    <= '0;
                fin  <= 1'b0;
            end else if (busy) begin
                if (fin) begin
                    if (cap_d == 2'b00 && !launch) begin
                        busy <= 1'b0;
                        done <= 1'b1;
                    end
                end else if (hc != 8'd0) begin
                    hc <= hc - 8'd1;
                end else begin
                    hc <= div;
                    n  <= n + 5'd1;
                    if (n[4]) fin <= 1'b1;
                    else sck_q <= !sck_q;
                end
            end
        end
    end

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) sr <= '0;
        else if (wr && reg_adr == 2'd0 && bidx[4:3] == 2'd0 && (bidx == 5'd0 ? !busy : dat_ok))
            sr[bidx[2:0]] <= d;
        else if (launch) sr <= {sr[6:0], 1'b0};
    end

    always_ff @(posedge clk_i) begin
        if (cap_d[1]) rxd <= {rxd[6:0], miso};
    end

    assign sck  = sck_q ^ cpol;
    assign mosi = sr[7];
    assign cs_n = !(csr || (autocs && busy));

    // -- Register read --------------------------------------------------------
    logic [7:0] rd;
    always_comb begin
        case (reg_adr)
            2'd0:    rd = rxd;
            2'd1:    rd = {6'd0, done, busy};
            2'd2:    rd = {3'd0, ie, autocs, csr, cpha, cpol};
            default: rd = div;
        endcase
    end
    assign q = reg_ok && rd[bidx[2:0]];

    // -- Interrupts -----------------------------------------------------------
    assign irq = ie && done;

    logic _unused;
    assign _unused = &{1'b0, adr_i[1:0], sel_i[3:1], rsp_end, rbeat};

endmodule

`default_nettype wire

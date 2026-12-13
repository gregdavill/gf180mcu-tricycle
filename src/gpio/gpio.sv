// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module gpio #(
    parameter int GPIO_NUM = 8,
    parameter logic [GPIO_NUM-1:0] INIT_ALT = '0,
    parameter logic [GPIO_NUM-1:0] INIT_PU  = '0
) (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    output logic [GPIO_NUM-1:0] alt_in_o,
    input  logic [GPIO_NUM-1:0] alt_out_i,
    input  logic [GPIO_NUM-1:0] alt_dir_i,
    output logic [GPIO_NUM-1:0] io_alt_o,

    output logic [GPIO_NUM-1:0] io_out_o,
    output logic [GPIO_NUM-1:0] io_dir_o,
    input  logic [GPIO_NUM-1:0] io_in_i,
    output logic [GPIO_NUM-1:0] io_pu_o,
    output logic [GPIO_NUM-1:0] io_pd_o,
    output logic [GPIO_NUM-1:0] io_slew_o,
    output logic [GPIO_NUM-1:0] io_schmit_o,

    output logic [3:0] irq_o
);

    localparam int W = GPIO_NUM;

    // -- SBUS interface -------------------------------------------------------
    logic        stb_i, we_i, ack_o, wbeat, rbeat, s_d_i, s_q_o;
    logic [ 3:0] sel_i;
    logic [11:0] adr_i;
    logic [ 4:0] bidx;

    sbus_port #(
        .AW(10),
        .DW(W)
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
        .d      (s_d_i),
        .rbeat  (rbeat),
        .bidx   (bidx),
        .rsp_end(),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (s_q_o)
    );
    wire s_sh_i = wbeat || rbeat;

    // -- Register decoding ----------------------------------------------------
    wire [9:0] word = adr_i[11:2];
    logic [3:0] rsel;
    logic       known;
    always_comb begin
        known = 1'b1;
        rsel  = 4'd0;
        if (word[9:2] == 8'd0) rsel = 4'd0;
        else if (word[9:2] == 8'd1) rsel = 4'd1;
        else if (word[9:5] == 5'd2) rsel = 4'd9;
        else begin
            case (word)
                10'h08:  rsel = 4'd2;
                10'h0c:  rsel = 4'd3;
                10'h10:  rsel = 4'd4;
                10'h20:  rsel = 4'd5;
                10'h21:  rsel = 4'd6;
                10'h22:  rsel = 4'd7;
                10'h23:  rsel = 4'd7;
                10'h24:  rsel = 4'd7;
                10'h28:  rsel = 4'd8;
                default: known = 1'b0;
            endcase
        end
    end
    wire [1:0] op = (word[9:3] == 7'd0) ? word[1:0] :
                    (word == 10'h23) ? 2'd1 : (word == 10'h24) ? 2'd2 : 2'd0;

    wire go = stb_i && !ack_o;
    wire cap = go && !we_i && known;
    wire upd = go && we_i && known;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) ack_o <= 1'b0;
        else ack_o <= go;
    end

    // -- Capture chain --------------------------------------------------------
    logic [W:0] chain;
    assign chain[W] = s_d_i;
    assign s_q_o    = known && chain[0];

    logic [W-1:0] pend;
    logic [1:0] line[W];

    genvar p;
    generate
        for (p = 0; p < W; p = p + 1) begin : gen_pin
            gpio_cell #(
                .INIT_ALT(INIT_ALT[p]),
                .INIT_PU (INIT_PU[p])
            ) u_cell (
                .clk     (clk_i),
                .rst_n   (rst_n),
                .shift   (s_sh_i),
                .cap     (cap),
                .upd     (upd && sel_i[p/8]),
                .rsel    (rsel),
                .op      (op),
                .si      (chain[p+1]),
                .so      (chain[p]),
                .alt_out (alt_out_i[p]),
                .alt_dir (alt_dir_i[p]),
                .pin_in  (io_in_i[p]),
                .alt_in  (alt_in_o[p]),
                .alt     (io_alt_o[p]),
                .out     (io_out_o[p]),
                .dir     (io_dir_o[p]),
                .pu      (io_pu_o[p]),
                .pd      (io_pd_o[p]),
                .slew    (io_slew_o[p]),
                .schmit  (io_schmit_o[p]),
                .cfg     (word[4:0]),
                .pend    (pend[p]),
                .line    (line[p])
            );
        end
    endgenerate

    // -- Read data ------------------------------------------------------------
    always_comb begin
        irq_o = '0;
        for (int i = 0; i < W; i++)
            for (int k = 0; k < 4; k++)
                if (pend[i] && line[i] == 2'(k)) irq_o[k] = 1'b1;
    end

    logic _unused;
    assign _unused = &{1'b0, bidx};

endmodule

module gpio_cell #(
    parameter bit INIT_ALT = 1'b0,
    parameter bit INIT_PU  = 1'b0
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       shift,
    input  wire       cap,
    input  wire       upd,
    input  wire [3:0] rsel,
    input  wire [1:0] op,
    input  wire       si,
    output logic      so,
    input  wire       alt_out,
    input  wire       alt_dir,
    input  wire       pin_in,
    output logic      alt_in,
    output logic      alt,
    output logic      out,
    output logic      dir,
    output logic      pu,
    output logic      pd,
    output logic      slew,
    output logic      schmit,
    input  wire [4:0] cfg,
    output logic      pend,
    output logic [1:0] line
);

    // -- Output and direction -------------------------------------------------
    logic r_out, r_dir;

    function automatic logic apply(input logic r, input logic d, input logic [1:0] o);
        case (o)
            2'd0:    return d;
            2'd1:    return r | d;
            2'd2:    return r & !d;
            default: return r ^ d;
        endcase
    endfunction

    logic sel_bit;
    always_comb begin
        case (rsel)
            4'd0:    sel_bit = r_out;
            4'd1:    sel_bit = r_dir;
            4'd4:    sel_bit = pin_in;
            4'd7:    sel_bit = alt;
            4'd8:    sel_bit = pend;
            default: sel_bit = 1'b0;
        endcase
    end

    always_ff @(posedge clk) begin
        if (cap) so <= sel_bit;
        else if (shift) so <= si;
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            r_out  <= 1'b0;
            r_dir  <= 1'b0;
            pu     <= INIT_PU;
            pd     <= 1'b0;
            slew   <= 1'b1;
            schmit <= 1'b1;
            alt    <= INIT_ALT;
        end else if (upd) begin
            case (rsel)
                4'd0:    r_out <= apply(r_out, so, op);
                4'd1:    r_dir <= apply(r_dir, so, op);
                4'd2:    pu <= so;
                4'd3:    pd <= so;
                4'd5:    slew <= so;
                4'd6:    schmit <= so;
                4'd7:    alt <= apply(alt, so, op);
                default: ;
            endcase
        end
    end

    // -- Interrupt detect -----------------------------------------------------
    logic [1:0] mode;
    logic       inv, prev;
    wire        cfg_wr = upd && so && (rsel == 4'd9);
    wire        clr = upd && so && (rsel == 4'd8);
    wire        lvl = pin_in ^ inv;
    wire        edge_ev = mode[0] ? (pin_in ^ prev) : (lvl && (prev == inv));

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            mode <= 2'd0;
            pend <= 1'b0;
        end else begin
            if (cfg_wr) mode <= cfg[1:0];
            pend <= !cfg_wr && ((mode == 2'd1) ? lvl : (mode[1] && ((pend && !clr) || edge_ev)));
        end
    end

    always_ff @(posedge clk) begin
        prev <= pin_in;
        if (cfg_wr) begin
            inv  <= cfg[2];
            line <= cfg[4:3];
        end
    end

    // -- Pad control ----------------------------------------------------------
    assign out    = alt ? alt_out : r_out;
    assign dir    = alt ? alt_dir : r_dir;
    assign alt_in = alt && pin_in;

endmodule

`default_nettype wire

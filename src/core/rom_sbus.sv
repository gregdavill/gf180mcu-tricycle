// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module rom_sbus #(
    parameter int unsigned INST_ID = 0
) (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,

    input  logic wrck,
    input  logic wrstn,
    input  logic select_wir,
    input  logic capture_wr,
    input  logic shift_wr,
    input  logic update_wr,
    input  logic wsi,
    output logic wso,
    output logic mbist_mode
);

    // -- SBUS port ------------------------------------------------------------
    logic        stb_i, we_i, ack_o, q;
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
        .sel    (),
        .adr    (adr_i),
        .wbeat  (),
        .d      (),
        .rbeat  (),
        .bidx   (beat),
        .rsp_end(),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (q)
    );

    // -- Read sequencing ------------------------------------------------------
    logic [31:0] dat;
    logic [ 7:0] rdt;
    logic [ 1:0] bsel;
    logic        busy, last, rd;
    logic        ce;

    assign q  = dat[beat];
    assign ce = busy && !last;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            busy  <= 1'b0;
            last  <= 1'b0;
            rd    <= 1'b0;
            bsel  <= '0;
            ack_o <= 1'b0;
        end else begin
            ack_o <= 1'b0;
            rd    <= ce;
            if (ce) begin
                bsel <= bsel + 2'd1;
                if (&bsel) last <= 1'b1;
            end
            if (rd && last) begin
                busy  <= 1'b0;
                last  <= 1'b0;
                ack_o <= 1'b1;
            end
            if (!busy && stb_i && !ack_o) begin
                if (we_i) ack_o <= 1'b1;
                else busy <= 1'b1;
            end
        end
    end

    always_ff @(posedge clk_i) begin
        if (rd) dat <= {rdt, dat[31:8]};
    end

    // -- Boot ROM -------------------------------------------------------------
    boot_rom #(
        .INST_ID(INST_ID)
    ) u_rom (
        .wrck      (wrck),
        .wrstn     (wrstn),
        .select_wir(select_wir),
        .capture_wr(capture_wr),
        .shift_wr  (shift_wr),
        .update_wr (update_wr),
        .wsi       (wsi),
        .wso       (wso),

        .clk       (clk_i),
        .ce        (ce),
        .adr       ({adr_i[10:2], bsel}),
        .rdt       (rdt),
        .mbist_mode(mbist_mode)
    );

    logic _unused;
    assign _unused = &{1'b0, adr_i[11], adr_i[1:0]};

endmodule

`default_nettype wire

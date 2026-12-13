// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module mailbox #(
    parameter int unsigned NUM_CORES = 1
) (
    input logic clk_i,
    input logic rst_n,

    input  logic rx_vld,
    input  logic rx,
    output logic tx_vld,
    output logic tx,
    input  logic dbg,

    output logic [NUM_CORES-1:0] irq_o
);

    localparam int unsigned N = NUM_CORES;

    logic        stb_i, we_i, ack_o, wbeat, d, q;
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
        .rbeat  (),
        .bidx   (bidx),
        .rsp_end(),
        .ack    (ack_o),
        .err    (1'b0),
        .q      (q)
    );

    logic [31:0] msg [N];
    logic [N-1:0] pend;
    logic [7:0]  sem;
    logic        sem_q;

    wire [9:0] reg_adr = adr_i[11:2];
    wire       is_msg = (reg_adr[9:4] == '0) && (32'(reg_adr[3:0]) < N);
    wire       is_pend = (reg_adr == 10'h010);
    wire       is_set = (reg_adr == 10'h011);
    wire       is_clr = (reg_adr == 10'h012);
    wire       is_sem = (reg_adr[9:3] == 7'h04);
    wire       bsel = sel_i[bidx[4:3]];
    wire       core_bit = (32'(bidx) < N);

    assign irq_o = pend;

    always_ff @(posedge clk_i or negedge rst_n) begin
        if (!rst_n) begin
            ack_o <= 1'b0;
            pend  <= '0;
            sem   <= '0;
            sem_q <= 1'b0;
            for (int n = 0; n < N; n++) msg[n] <= '0;
        end else begin
            ack_o <= stb_i && !ack_o;
            if (wbeat && bsel) begin
                if (is_msg) msg[reg_adr[3:0]][bidx] <= d;
                if (core_bit && d && is_set) pend[bidx] <= 1'b1;
                if (core_bit && d && is_clr) pend[bidx] <= 1'b0;
                if (is_sem && bidx == 5'd0) sem[reg_adr[2:0]] <= d;
            end
            if (stb_i && !ack_o && !we_i && is_sem) begin
                sem_q <= sem[reg_adr[2:0]];
                if (!dbg) sem[reg_adr[2:0]] <= 1'b1;
            end
        end
    end

    wire [31:0] msg_q = msg[reg_adr[3:0]];
    assign q = is_msg ? msg_q[bidx] : (is_pend && core_bit && pend[bidx]) ||
               (is_sem && bidx == 5'd0 && sem_q);

    logic _unused;
    assign _unused = &{1'b0, adr_i[1:0]};

endmodule

`default_nettype wire

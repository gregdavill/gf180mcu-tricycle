// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module sbus_port #(
    parameter int unsigned AW = 10,
    parameter int unsigned DW = 32
) (
    input wire clk,
    input wire rst_n,

    input  wire  rx_vld,
    input  wire  rx,
    output logic tx_vld,
    output logic tx,

    output logic          stb,
    output logic          we,
    output logic [   3:0] sel,
    output logic [AW+1:0] adr,
    output logic          wbeat,
    output logic          d,
    output logic          rbeat,
    output logic [   4:0] bidx,
    output logic          rsp_end,
    input  wire           ack,
    input  wire           err,
    input  wire           q
);

    localparam int unsigned HW = 5 + AW;

    logic [HW-1:0] hdr;
    logic          rx_q;
    logic [   5:0] cnt;
    logic          rerr;

    assign we  = hdr[0];
    assign sel = hdr[4:1];
    assign adr = {hdr[HW-1:5], 2'b00};

    assign wbeat   = rx_vld && cnt >= 6'(HW) && cnt < 6'(HW + DW);
    assign d       = rx;
    assign rbeat   = tx_vld && !we && !rerr && cnt < 6'(DW);
    assign bidx    = tx_vld ? cnt[4:0] : 5'(cnt - 6'(HW));
    assign tx      = rerr || (rbeat && q);
    assign rsp_end = tx_vld && (we || rerr || cnt == 6'd31);

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rx_q   <= 1'b0;
            stb    <= 1'b0;
            tx_vld <= 1'b0;
            cnt    <= '0;
            rerr   <= 1'b0;
        end else begin
            rx_q <= rx_vld;
            if (rx_vld) cnt <= cnt + 1'b1;
            if (rx_q && !rx_vld) begin
                stb <= 1'b1;
                cnt <= '0;
            end
            if (stb && ack) begin
                stb    <= 1'b0;
                tx_vld <= 1'b1;
                rerr   <= err;
            end
            if (tx_vld) begin
                if (rsp_end) begin
                    tx_vld <= 1'b0;
                    rerr   <= 1'b0;
                    cnt    <= '0;
                end else begin
                    cnt <= cnt + 1'b1;
                end
            end
        end
    end

    always_ff @(posedge clk) begin
        if (rx_vld && cnt < 6'(HW)) hdr <= {rx, hdr[HW-1:1]};
    end

endmodule

`default_nettype wire

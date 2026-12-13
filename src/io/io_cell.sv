// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

`ifdef USE_POWER_PINS
`define IO_CELL_PWR .VDD(VDD), .VSS(VSS), .VNW(VDD), .VPW(VSS),
`else
`define IO_CELL_PWR
`endif

module io_cell #(
    parameter bit DDR_OUT = 1'b1,
    parameter bit DDR_IN  = 1'b1
) (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif

    input  wire clk,
    input  wire rst_n,

    input  wire o_rise,
    input  wire o_fall,
    input  wire oe,
    output wire i_rise,
    output wire i_fall,

    output wire pad_a,
    output wire pad_oe,
    input  wire pad_y
);

    gf180mcu_as_sc_mcu7t3v3__dfsrtp_2 u_oe (
        `IO_CELL_PWR
        .CLK(clk), .D(oe), .RN(rst_n), .SN(1'b1), .Q(pad_oe)
    );

    // -- Pad cells ------------------------------------------------------------
    generate
        if (DDR_OUT) begin : g_oddr
            wire q_rise, q_fall, fall_r, d_rise, d_fall;

            gf180mcu_as_sc_mcu7t3v3__xor2_2 u_d_rise_x (
                `IO_CELL_PWR
                .A(o_rise), .B(q_fall), .Y(d_rise)
            );
            gf180mcu_as_sc_mcu7t3v3__dfsrtp_2 u_q_rise (
                `IO_CELL_PWR
                .CLK(clk), .D(d_rise), .RN(rst_n), .SN(1'b1), .Q(q_rise)
            );
            gf180mcu_as_sc_mcu7t3v3__dfsrtp_2 u_fall_r (
                `IO_CELL_PWR
                .CLK(clk), .D(o_fall), .RN(rst_n), .SN(1'b1), .Q(fall_r)
            );
            gf180mcu_as_sc_mcu7t3v3__xor2_2 u_d_fall_x (
                `IO_CELL_PWR
                .A(fall_r), .B(q_rise), .Y(d_fall)
            );
            gf180mcu_as_sc_mcu7t3v3__dfxtn_2 u_q_fall (
                `IO_CELL_PWR
                .CLK(clk), .D(d_fall), .Q(q_fall)
            );
            gf180mcu_as_sc_mcu7t3v3__xor2_2 u_xor (
                `IO_CELL_PWR
                .A(q_rise), .B(q_fall), .Y(pad_a)
            );
        end else begin : g_sdr_out
            gf180mcu_as_sc_mcu7t3v3__dfsrtp_2 u_q_rise (
                `IO_CELL_PWR
                .CLK(clk), .D(o_rise), .RN(rst_n), .SN(1'b1), .Q(pad_a)
            );
            wire _unused = o_fall;
        end

        gf180mcu_as_sc_mcu7t3v3__dfxtp_2 u_i_rise (
            `IO_CELL_PWR
            .CLK(clk), .D(pad_y), .Q(i_rise)
        );

        if (DDR_IN) begin : g_iddr
            wire fall_n;
            gf180mcu_as_sc_mcu7t3v3__dfxtn_2 u_i_fall_n (
                `IO_CELL_PWR
                .CLK(clk), .D(pad_y), .Q(fall_n)
            );
            gf180mcu_as_sc_mcu7t3v3__dfxtp_2 u_i_fall (
                `IO_CELL_PWR
                .CLK(clk), .D(fall_n), .Q(i_fall)
            );
        end else begin : g_sdr_in
            assign i_fall = i_rise;
        end
    endgenerate

endmodule

`undef IO_CELL_PWR

`default_nettype wire

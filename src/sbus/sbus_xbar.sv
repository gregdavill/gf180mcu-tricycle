// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module sbus_xbar #(
    parameter int unsigned N = 2,
    parameter logic [31:0] PRESENT = '1,
    parameter logic [31:0] DBG = '0
) (
    input wire clk,
    input wire rst_n,

    input  wire          m_req   [N],
    input  wire  [  3:0] m_idx   [N],
    input  wire          m_mem   [N],
    output logic         m_gnt   [N],
    output logic         m_err   [N],
    input  wire          m_tx_vld[N],
    input  wire          m_tx    [N],
    output logic         m_rx_vld[N],
    output logic         m_rx    [N],

    output logic         s_rx_vld[32],
    output logic         s_rx    [32],
    input  wire          s_tx_vld[32],
    input  wire          s_tx    [32],
    output logic         s_dbg   [32]
);

    // -- Arbitration state ----------------------------------------------------
    logic [N-1:0] own [32];
    logic         busy[32];
    logic         rsp [32];
    logic [N-1:0] gvec[32];
    logic [  4:0] win [N];
    always_comb for (int m = 0; m < N; m++) win[m] = {m_mem[m], m_idx[m]};

    // -- Grant selection ------------------------------------------------------
    always_comb begin
        for (int s = 0; s < 32; s++) begin
            logic [N-1:0] r, hi, pick;
            logic [  N:0] upto;
            for (int m = 0; m < N; m++) r[m] = m_req[m] && win[m] == 5'(s);
            upto = {own[s], 1'b0} - (N + 1)'(1);
            hi   = r & ~upto[N-1:0];
            pick = (hi != '0) ? hi : r;
            gvec[s] = '0;
            if (PRESENT[s] && !busy[s]) gvec[s] = pick & (~pick + N'(1));
        end
    end

    // -- Ownership tracking ---------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (int s = 0; s < 32; s++) begin
                own[s]  <= '0;
                busy[s] <= 1'b0;
                rsp[s]  <= 1'b0;
            end
            for (int m = 0; m < N; m++) begin
                m_gnt[m] <= 1'b0;
                m_err[m] <= 1'b0;
            end
        end else begin
            for (int s = 0; s < 32; s++) begin
                if (PRESENT[s]) begin
                    rsp[s] <= busy[s] && s_tx_vld[s];
                    if (rsp[s] && !s_tx_vld[s]) busy[s] <= 1'b0;
                    else if (gvec[s] != '0) begin
                        own[s]  <= gvec[s];
                        busy[s] <= 1'b1;
                    end
                end
            end
            for (int m = 0; m < N; m++) begin
                m_gnt[m] <= 1'b0;
                for (int s = 0; s < 32; s++) if (gvec[s][m]) m_gnt[m] <= 1'b1;
                m_err[m] <= m_req[m] && !PRESENT[win[m]] && !m_err[m];
            end
        end
    end

    // -- Response routing -----------------------------------------------------
    always_comb begin
        for (int s = 0; s < 32; s++) begin
            s_rx_vld[s] = 1'b0;
            s_rx[s]     = 1'b0;
            s_dbg[s]    = 1'b0;
            for (int m = 0; m < N; m++) begin
                if (busy[s] && own[s][m]) begin
                    s_rx_vld[s] = s_rx_vld[s] | m_tx_vld[m];
                    s_rx[s]     = s_rx[s] | m_tx[m];
                    s_dbg[s]    = s_dbg[s] | DBG[m];
                end
            end
        end
        for (int m = 0; m < N; m++) begin
            m_rx_vld[m] = 1'b0;
            m_rx[m]     = 1'b0;
            for (int s = 0; s < 32; s++) begin
                if (PRESENT[s] && busy[s] && own[s][m]) begin
                    m_rx_vld[m] = m_rx_vld[m] | s_tx_vld[s];
                    m_rx[m]     = m_rx[m] | s_tx[s];
                end
            end
        end
    end

endmodule

`default_nettype wire

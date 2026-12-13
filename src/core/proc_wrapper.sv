// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module proc_wrapper #(
    parameter int unsigned INST_ID = 0,
    parameter int unsigned HARTID = 0,
    parameter logic [31:0] RESET_PC = 32'h4000_0000,
    parameter int unsigned memsize = 512
) (
`ifdef USE_POWER_PINS
    inout wire VDD,
    inout wire VSS,
`endif

    input logic i_clk,
    input logic i_rst,
    input logic i_run,
    input logic i_rom_mbist,
    input logic i_irq_ser,
    input logic i_irq_sof,

    output logic       sb_req,
    output logic [3:0] sb_idx,
    output logic       sb_mem,
    input  logic       sb_gnt,
    input  logic       sb_err,
    output logic       sb_tx_vld,
    output logic       sb_tx,
    input  logic       sb_rx_vld,
    input  logic       sb_rx,

    input  logic                       i_cm_sel,
    input  logic                       i_cm_we,
    input  logic [$clog2(memsize)-1:0] i_cm_adr,
    input  logic [                7:0] i_cm_wdat,
    output logic [                7:0] o_cm_rdat,

    input  logic        i_dbg_rst,
    input  logic        i_dbg_x0real,
    input  logic        i_dbg_hartreset,
    input  logic        i_dbg_haltreq,
    input  logic        i_dbg_resumereq,
    input  logic        i_dbg_resethaltreq,
    output logic        o_dbg_halted,
    output logic        o_dbg_reset,
    output logic [31:0] o_dbg_pc,
    input  logic        i_dbg_exec,
    input  logic [31:0] i_dbg_inj_rdt,
    output logic        o_dbg_inj_beat2,
    input  logic        i_dbg_csr_req,
    input  logic        i_dbg_csr_we,
    input  logic [ 3:0] i_dbg_csr_addr,
    input  logic [ 4:0] i_dbg_csr_pos,
    input  logic        i_dbg_csr_wbit,
    output logic        o_dbg_csr_rbit,

    input  logic wrck,
    input  logic wrstn,
    input  logic select_wir,
    input  logic capture_wr,
    input  logic shift_wr,
    input  logic update_wr,
    input  logic wsi,
    output logic wso
);

    localparam aw = $clog2(memsize);

    // -- Memory and halt state ------------------------------------------------
    logic [aw-1:0] proc_sram_waddr;
    logic [   7:0] proc_sram_wdata;
    logic          proc_sram_wen;
    logic [aw-1:0] proc_sram_raddr;
    logic          proc_sram_ren;

    logic [aw-1:0] sram_waddr;
    logic          sram_wen;
    logic [   7:0] sram_wdata;
    logic [aw-1:0] sram_raddr;
    logic [   7:0] sram_rdata;

    logic          mbist_mode;
    logic          held;

    // -- Core reset control ---------------------------------------------------
    logic dbg_hold;
    assign held = !i_run & !(i_dbg_haltreq | dbg_hold);

    logic core_rst, rst_want, m_idle;
    logic [31:0] wb_adr, wb_dat;
    logic [ 3:0] wb_sel;
    logic wb_we, wb_stb, wb_ifetch, wb_ack, wb_err, wb_sh, wb_sd;
    logic [31:0] wb_rdt;
    assign rst_want = held | mbist_mode | i_rom_mbist | i_dbg_hartreset;
    always_ff @(posedge i_clk or negedge i_rst) begin
        if (!i_rst) core_rst <= 1'b1;
        else core_rst <= rst_want & (core_rst | (m_idle & !wb_stb));
    end
    assign o_dbg_reset = core_rst;

    // -- SRAM port mux --------------------------------------------------------
    always_comb begin
        if (i_cm_sel) begin
            sram_waddr = i_cm_adr;
            sram_wen   = i_cm_sel & i_cm_we;
            sram_wdata = i_cm_wdat;
            sram_raddr = i_cm_adr;
        end else begin
            sram_waddr = proc_sram_waddr;
            sram_wen   = proc_sram_wen;
            sram_wdata = proc_sram_wdata;
            sram_raddr = proc_sram_raddr;
        end
    end
    assign o_cm_rdat = sram_rdata;

    // -- SBUS master ----------------------------------------------------------
    logic sram_ren;
    assign sram_ren = i_cm_sel | proc_sram_ren;

    logic m_req, m_gnt, m_tx_vld, m_tx, m_rx_vld, m_rx, local_win;

    sbus_master u_sbus (
        .clk   (i_clk),
        .rst_n (i_rst),
        .wb_adr(wb_adr),
        .wb_sel(wb_sel),
        .wb_we (wb_we),
        .wb_stb(wb_stb && !core_rst),
        .ifetch(wb_ifetch),
        .wb_ack(wb_ack),
        .rdt   (wb_rdt),
        .idle  (m_idle),
        .wb_err(wb_err),
        .sh    (wb_sh),
        .sd    (wb_sd),
        .sq    (wb_dat[0]),
        .req   (m_req),
        .idx   (sb_idx),
        .mem   (sb_mem),
        .loc   (local_win),
        .gnt   (m_gnt),
        .err   (sb_err),
        .tx_vld(m_tx_vld),
        .tx    (m_tx),
        .rx_vld(m_rx_vld),
        .rx    (m_rx)
    );

    // -- Local SBUS responder -------------------------------------------------
    logic l_gnt, l_own, l_rsp, l_tx_vld, l_tx;

    always_ff @(posedge i_clk or negedge i_rst) begin
        if (!i_rst) begin
            l_gnt <= 1'b0;
            l_own <= 1'b0;
            l_rsp <= 1'b0;
        end else begin
            l_gnt <= m_req && local_win && !l_own && !l_gnt;
            l_rsp <= l_own && l_tx_vld;
            if (l_gnt) l_own <= 1'b1;
            else if (l_rsp && !l_tx_vld) l_own <= 1'b0;
        end
    end

    assign sb_req    = m_req && !local_win;
    assign m_gnt     = sb_gnt | l_gnt;
    assign sb_tx_vld = m_tx_vld && !l_own;
    assign sb_tx     = m_tx && !l_own;
    assign m_rx_vld  = sb_rx_vld | l_tx_vld;
    assign m_rx      = sb_rx | (l_tx && l_tx_vld);

    // -- Interrupt controller -------------------------------------------------
    logic c_irq;

    clic u_clic (
        .clk_i  (i_clk),
        .rst_n  (i_rst),
        .rx_vld (m_tx_vld && l_own),
        .rx     (m_tx && l_own),
        .tx_vld (l_tx_vld),
        .tx     (l_tx),
        .irq_ser(i_irq_ser),
        .irq_sof(i_irq_sof),
        .irq_o  (c_irq)
    );

    // -- Processor core -------------------------------------------------------
    servile_core #(
        .memsize (memsize),
        .WITH_C  (1),
        .WITH_CSR(1),
        .HARTID  (4'(HARTID)),
        .RESET_PC(RESET_PC)
    ) u_proc (
        .i_clk(i_clk),
        .i_rst(core_rst),

        .i_timer_irq(c_irq && !dbg_hold),

        .o_sram_waddr(proc_sram_waddr),
        .o_sram_wdata(proc_sram_wdata),
        .o_sram_wen  (proc_sram_wen),
        .o_sram_raddr(proc_sram_raddr),
        .i_sram_rdata(sram_rdata),
        .o_sram_ren  (proc_sram_ren),

        .o_wb_adr(wb_adr),
        .o_wb_dat(wb_dat),
        .o_wb_sel(wb_sel),
        .o_wb_we (wb_we),
        .o_wb_stb(wb_stb),
        .o_wb_ifetch(wb_ifetch),
        .i_wb_ack(wb_ack),
        .i_wb_rdt(wb_rdt),
        .i_wb_err(wb_err),
        .i_wb_sh (wb_sh),
        .i_wb_sd (wb_sd),

        .i_dbg_rst         (i_dbg_rst),
        .i_dbg_x0real      (i_dbg_x0real),
        .i_dbg_haltreq     (i_dbg_haltreq),
        .i_dbg_resumereq   (i_dbg_resumereq),
        .i_dbg_resethaltreq(i_dbg_resethaltreq),
        .o_dbg_halted      (o_dbg_halted),
        .o_dbg_hold        (dbg_hold),
        .o_dbg_pc          (o_dbg_pc),
        .i_dbg_exec        (i_dbg_exec),
        .i_dbg_inj_rdt     (i_dbg_inj_rdt),
        .o_dbg_inj_beat2   (o_dbg_inj_beat2),
        .i_dbg_csr_req     (i_dbg_csr_req),
        .i_dbg_csr_we      (i_dbg_csr_we),
        .i_dbg_csr_addr    (i_dbg_csr_addr),
        .i_dbg_csr_pos     (i_dbg_csr_pos),
        .i_dbg_csr_wbit    (i_dbg_csr_wbit),
        .o_dbg_csr_rbit    (o_dbg_csr_rbit)
    );

    // -- SRAM and MBIST wrapper -----------------------------------------------
    (* keep *)
    mbist_r1w_wrap #(
        .DEPTH     (memsize),
        .WIDTH     (8),
        .INST_ID   (INST_ID),
        .P2_CLK_MUX(1'b0)
    ) u_sram (
        .wrck      (wrck),
        .wrstn     (wrstn),
        .select_wir(select_wir),
        .capture_wr(capture_wr),
        .shift_wr  (shift_wr),
        .update_wr (update_wr),
        .wsi       (wsi),
        .wso       (wso),

        .clk  (i_clk),
        .f_ce1(sram_wen),
        .f_a1 (sram_waddr),
        .f_d1 (sram_wdata),
        .f_we1(sram_wen),
        .f_q1 (),

        .f_clk2  (i_clk),
        .f_rst2_n(i_rst),
        .f_ce2   (sram_ren),
        .f_a2    (sram_raddr),
        .f_q2    (sram_rdata),

        .mbist_mode(mbist_mode)
    );

endmodule

`default_nettype wire

// SPDX-FileCopyrightText: © 2025 XXX Authors
// SPDX-License-Identifier: Apache-2.0

`default_nettype none

module chip_core #(
    parameter NUM_BIDIR_PADS
) (
`ifdef USE_POWER_PINS
    inout wire VDD,
    inout wire VSS,
`endif

    input logic clk,
    input logic rst_n,

    input  logic [NUM_BIDIR_PADS-1:0] bidir_in,
    output logic [NUM_BIDIR_PADS-1:0] bidir_out,
    output logic [NUM_BIDIR_PADS-1:0] bidir_oe,
    output logic [NUM_BIDIR_PADS-1:0] bidir_cs,
    output logic [NUM_BIDIR_PADS-1:0] bidir_sl,
    output logic [NUM_BIDIR_PADS-1:0] bidir_ie,
    output logic [NUM_BIDIR_PADS-1:0] bidir_pu,
    output logic [NUM_BIDIR_PADS-1:0] bidir_pd
);

    // -- Pad and GPIO nets ----------------------------------------------------
    parameter memsize = 512;
    localparam aw = $clog2(memsize);

    logic [31:0] gpio_a_alt_in, gpio_a_alt_out, gpio_a_alt_dir, gpio_a_alt;
    logic [31:0] gpio_a_in, gpio_a_out, gpio_a_dir;
    logic [31:0] gpio_a_schmit, gpio_a_slew, gpio_a_pu, gpio_a_pd;

    localparam integer NUM_JTAG_PADS = 2;
    localparam integer JTAG_PAD = NUM_BIDIR_PADS - NUM_JTAG_PADS;
    localparam integer GPIOB_NUM = NUM_BIDIR_PADS - 32 - NUM_JTAG_PADS;
    logic [GPIOB_NUM-1:0] gpio_b_alt_in, gpio_b_alt_out, gpio_b_alt_dir, gpio_b_alt;
    logic [GPIOB_NUM-1:0] gpio_b_in, gpio_b_out, gpio_b_dir;
    logic [GPIOB_NUM-1:0] gpio_b_schmit, gpio_b_slew, gpio_b_pu, gpio_b_pd;

    // -- Reset synchroniser ---------------------------------------------------
    logic [1:0] rst_n_sync_r;
    logic       rst_n_por;
    logic       rst_n_sync;
    logic       dbg_ndmreset;
    logic       wdt_rst;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rst_n_sync_r <= '0;
        end else begin
            rst_n_sync_r <= {rst_n_sync_r[0], 1'b1};
        end
    end
    assign rst_n_por = rst_n_sync_r[1];

    always_ff @(posedge clk or negedge rst_n_por) begin
        if (!rst_n_por) begin
            rst_n_sync <= 1'b0;
        end else begin
            rst_n_sync <= !(dbg_ndmreset || wdt_rst);
        end
    end

    // -- SBUS slave map -------------------------------------------------------
`ifndef NUM_PROC_CORES
`define NUM_PROC_CORES 3
`endif
    localparam integer NUM_PROC_CORES = `NUM_PROC_CORES;
    localparam bit WITH_TIMER = 1'b1;

    localparam integer ROM_IDX = 0;
    localparam integer GRAM_IDX = 1;
    localparam integer COREMEM_IDX = 2;
    localparam integer GPIOA_IDX = 3;
    localparam integer GPIOB_IDX = 4;
    localparam integer PSM0_IDX = 5;
    localparam integer PSM0_BR_IDX = 6;
    localparam integer PSM1_IDX = 7;
    localparam integer PSM1_BR_IDX = 8;
    localparam integer TIMER0_IDX = 9;
    localparam integer UART_IDX = 10;
    localparam integer SPI_IDX = 11;
    localparam integer I2C_IDX = 12;
    localparam integer DMA_IDX = 13;
    localparam integer MBOX_IDX = 14;
    localparam integer SYSCTL_IDX = 15;
    localparam integer PSM1_MEM_IDX = 16;
    localparam integer PSM0_MEM_IDX = 17;
    localparam logic [31:0] SBUS_PRESENT = 32'(WITH_TIMER) << TIMER0_IDX |
        32'(1) << GPIOA_IDX | 32'(1) << GPIOB_IDX | 32'(1) << SYSCTL_IDX |
        32'(1) << COREMEM_IDX | 32'(1) << PSM0_IDX | 32'(1) << PSM0_BR_IDX |
        32'(1) << PSM0_MEM_IDX | 32'(1) << PSM1_IDX | 32'(1) << PSM1_BR_IDX |
        32'(1) << PSM1_MEM_IDX | 32'(1) << GRAM_IDX | 32'(1) << ROM_IDX |
        32'(1) << MBOX_IDX | 32'(1) << UART_IDX | 32'(1) << SPI_IDX |
        32'(1) << I2C_IDX | 32'(1) << DMA_IDX;
    genvar i;

    // -- SBUS master and slave nets -------------------------------------------
    localparam integer NUM_MASTERS = NUM_PROC_CORES + 2;
    localparam integer DMA_M = NUM_PROC_CORES;
    localparam integer DBG_M = NUM_PROC_CORES + 1;
    logic       sb_req     [NUM_MASTERS];
    logic [3:0] sb_idx     [NUM_MASTERS];
    logic       sb_mem     [NUM_MASTERS];
    logic       sb_gnt     [NUM_MASTERS];
    logic       sb_err     [NUM_MASTERS];
    logic       sb_tx_vld  [NUM_MASTERS];
    logic       sb_tx      [NUM_MASTERS];
    logic       sb_rx_vld  [NUM_MASTERS];
    logic       sb_rx      [NUM_MASTERS];
    logic       sb_s_rx_vld[32];
    logic       sb_s_rx    [32];
    logic       sb_s_tx_vld[32];
    logic       sb_s_tx    [32];
    logic       sb_s_dbg   [32];

    // -- Interrupt nets -------------------------------------------------------
    logic                      irq_ser, irq_sof;
    logic [               3:0] timer0_irq;
    logic [               1:0] psm0_irq, psm1_irq;
    logic [NUM_PROC_CORES-1:0] mbox_irq;
    logic [               3:0] gpio_a_irq, gpio_b_irq;
    localparam integer MBOX_IRQS = NUM_PROC_CORES < 3 ? NUM_PROC_CORES : 3;
    if (NUM_PROC_CORES > 3) begin : g_mbox_irq_limit
        initial $warning("mailbox: only cores 0-2 have a doorbell interrupt (CLIC sources 13-15)");
    end

    // -- Core control and core memory nets ------------------------------------
    logic [NUM_PROC_CORES-1:0] core_run;
    logic [NUM_PROC_CORES-1:0] cm_sel;
    logic                      cm_we;
    logic [aw-1:0]             cm_adr;
    logic [7:0]                cm_wdat;
    logic [7:0]                cm_rdat[NUM_PROC_CORES];

    // -- JTAG, cJTAG and MBIST test access ------------------------------------
    logic jtag_tckc, jtag_tmsc_i, jtag_tmsc_o, jtag_tmsc_oe, jtag_online;
    logic jtag_trst_n;

    logic jtag_tck, jtag_tms, jtag_tdi, jtag_tdo, jtag_tdo_oe;
    logic [4:0] jtag_user_ir;
    logic jtag_user_capture, jtag_user_shift, jtag_user_update;
    logic jtag_user_sel, jtag_user_tdo;
    logic mbist_wrck, mbist_wrstn, mbist_select_wir;
    logic mbist_capture_wr, mbist_shift_wr, mbist_update_wr;
    logic mbist_ws[NUM_PROC_CORES + 5];
    logic rom_mbist;
    logic mbist_tck_sel;

    cjtag_bridge u_cjtag (
        .rst_n  (rst_n),
        .tckc   (jtag_tckc),
        .tmsc_i (jtag_tmsc_i),
        .tmsc_o (jtag_tmsc_o),
        .tmsc_oe(jtag_tmsc_oe),
        .tck    (jtag_tck),
        .tms    (jtag_tms),
        .tdi    (jtag_tdi),
        .trst_n (jtag_trst_n),
        .tdo    (jtag_tdo),
        .online (jtag_online)
    );

    jtag_tap u_jtag_tap (
        .tck    (jtag_tck),
        .tms    (jtag_tms),
        .tdi    (jtag_tdi),
        .trst_n (jtag_trst_n),
        .tdo    (jtag_tdo),
        .tdo_oe (jtag_tdo_oe),

        .wrck      (mbist_wrck),
        .wrstn     (mbist_wrstn),
        .select_wir(mbist_select_wir),
        .capture_wr(mbist_capture_wr),
        .shift_wr  (mbist_shift_wr),
        .update_wr (mbist_update_wr),
        .wsi       (mbist_ws[0]),
        .wso       (mbist_ws[NUM_PROC_CORES+4]),

        .tck_sel(mbist_tck_sel),

        .user_ir        (jtag_user_ir),
        .user_capture_dr(jtag_user_capture),
        .user_shift_dr  (jtag_user_shift),
        .user_update_dr (jtag_user_update),
        .user_sel       (jtag_user_sel),
        .user_tdo       (jtag_user_tdo)
    );

    // -- Debug transport and debug module -------------------------------------
    logic        dmi_req_tgl, dmi_ack_tgl;
    logic [ 6:0] dmi_req_addr;
    logic [31:0] dmi_req_data, dmi_rsp_data;
    logic [ 1:0] dmi_req_op;

    dbg_dtm u_dbg_dtm (
        .tck       (jtag_tck),
        .trst_n    (jtag_trst_n),
        .ir        (jtag_user_ir),
        .capture_dr(jtag_user_capture),
        .shift_dr  (jtag_user_shift),
        .update_dr (jtag_user_update),
        .tdi       (jtag_tdi),
        .tdo       (jtag_user_tdo),
        .selected  (jtag_user_sel),
        .req_tgl   (dmi_req_tgl),
        .req_addr  (dmi_req_addr),
        .req_data  (dmi_req_data),
        .req_op    (dmi_req_op),
        .ack_tgl   (dmi_ack_tgl),
        .rsp_data  (dmi_rsp_data)
    );

    logic                      dbg_cfg_rst;
    logic [NUM_PROC_CORES-1:0] dbg_hartreset, dbg_haltreq, dbg_resumereq, dbg_resethaltreq;
    logic [NUM_PROC_CORES-1:0] dbg_halted, dbg_in_reset;
    logic [              31:0] dbg_pc[NUM_PROC_CORES];
    logic [NUM_PROC_CORES-1:0] dbg_exec, dbg_inj_beat2, dbg_x0real;
    logic [              31:0] dbg_inj_rdt;
    logic [NUM_PROC_CORES-1:0] dbg_csr_req, dbg_csr_rbit;
    logic                      dbg_csr_we, dbg_csr_wbit;
    logic [               3:0] dbg_csr_addr;
    logic [               4:0] dbg_csr_pos;

    logic                      dbg_cm_req;
    logic [NUM_PROC_CORES-1:0] dbg_cm_sel, coremem_sel;
    logic                      dbg_cm_we, coremem_we;
    logic [aw-1:0]             dbg_cm_adr, coremem_adr;
    logic [7:0]                dbg_cm_wdat, coremem_wdat;

    assign cm_sel  = dbg_cm_req ? dbg_cm_sel : coremem_sel;
    assign cm_we   = dbg_cm_req ? dbg_cm_we : coremem_we;
    assign cm_adr  = dbg_cm_req ? dbg_cm_adr : coremem_adr;
    assign cm_wdat = dbg_cm_req ? dbg_cm_wdat : coremem_wdat;

    dbg_dm #(
        .NUM_HARTS(NUM_PROC_CORES),
        .MEMSIZE  (memsize)
    ) u_dbg_dm (
        .clk  (clk),
        .rst_n(rst_n_por),

        .req_tgl (dmi_req_tgl),
        .req_addr(dmi_req_addr),
        .req_data(dmi_req_data),
        .req_op  (dmi_req_op),
        .ack_tgl (dmi_ack_tgl),
        .rsp_data(dmi_rsp_data),

        .ndmreset(dbg_ndmreset),
        .sys_rst_n(rst_n_sync),

        .hart_dbg_rst     (dbg_cfg_rst),
        .hart_reset       (dbg_hartreset),
        .hart_haltreq     (dbg_haltreq),
        .hart_resumereq   (dbg_resumereq),
        .hart_resethaltreq(dbg_resethaltreq),
        .hart_halted      (dbg_halted),
        .hart_in_reset    (dbg_in_reset),
        .hart_pc          (dbg_pc),
        .hart_exec        (dbg_exec),
        .hart_x0real      (dbg_x0real),
        .inj_rdt          (dbg_inj_rdt),
        .hart_inj_beat2   (dbg_inj_beat2),
        .hart_csr_req     (dbg_csr_req),
        .hart_csr_we      (dbg_csr_we),
        .hart_csr_addr    (dbg_csr_addr),
        .hart_csr_pos     (dbg_csr_pos),
        .hart_csr_wbit    (dbg_csr_wbit),
        .hart_csr_rbit    (dbg_csr_rbit),
        .cm_req           (dbg_cm_req),
        .cm_sel           (dbg_cm_sel),
        .cm_we            (dbg_cm_we),
        .cm_adr           (dbg_cm_adr),
        .cm_wdat          (dbg_cm_wdat),
        .cm_rdat          (cm_rdat),

        .sb_req   (sb_req[DBG_M]),
        .sb_idx   (sb_idx[DBG_M]),
        .sb_mem   (sb_mem[DBG_M]),
        .sb_gnt   (sb_gnt[DBG_M]),
        .sb_err   (sb_err[DBG_M]),
        .sb_tx_vld(sb_tx_vld[DBG_M]),
        .sb_tx    (sb_tx[DBG_M]),
        .sb_rx_vld(sb_rx_vld[DBG_M]),
        .sb_rx    (sb_rx[DBG_M])
    );

    // -- Processor cores ------------------------------------------------------
    generate
        for (i = 0; i < NUM_PROC_CORES; i = i + 1) begin : gen_proc_wrapper
            proc_wrapper #(
                .INST_ID    (i),
                .HARTID     (i),
                .memsize (memsize)
            ) u_proc_wrapper (
`ifdef USE_POWER_PINS
                .VDD(VDD),
                .VSS(VSS),
`endif

                .i_clk(clk),
                .i_rst(rst_n_sync),
                .i_run(core_run[i]),
                .i_rom_mbist(rom_mbist),
                .i_irq_ser(irq_ser),
                .i_irq_sof(irq_sof),

                .sb_req   (sb_req[i]),
                .sb_idx   (sb_idx[i]),
                .sb_mem   (sb_mem[i]),
                .sb_gnt   (sb_gnt[i]),
                .sb_err   (sb_err[i]),
                .sb_tx_vld(sb_tx_vld[i]),
                .sb_tx    (sb_tx[i]),
                .sb_rx_vld(sb_rx_vld[i]),
                .sb_rx    (sb_rx[i]),

                .i_cm_sel (cm_sel[i]),
                .i_cm_we  (cm_we),
                .i_cm_adr (cm_adr),
                .i_cm_wdat(cm_wdat),
                .o_cm_rdat(cm_rdat[i]),

                .i_dbg_rst         (dbg_cfg_rst),
                .i_dbg_x0real      (dbg_x0real[i]),
                .i_dbg_hartreset   (dbg_hartreset[i]),
                .i_dbg_haltreq     (dbg_haltreq[i]),
                .i_dbg_resumereq   (dbg_resumereq[i]),
                .i_dbg_resethaltreq(dbg_resethaltreq[i]),
                .o_dbg_halted      (dbg_halted[i]),
                .o_dbg_reset       (dbg_in_reset[i]),
                .o_dbg_pc          (dbg_pc[i]),
                .i_dbg_exec        (dbg_exec[i]),
                .i_dbg_inj_rdt     (dbg_inj_rdt),
                .o_dbg_inj_beat2   (dbg_inj_beat2[i]),
                .i_dbg_csr_req     (dbg_csr_req[i]),
                .i_dbg_csr_we      (dbg_csr_we),
                .i_dbg_csr_addr    (dbg_csr_addr),
                .i_dbg_csr_pos     (dbg_csr_pos),
                .i_dbg_csr_wbit    (dbg_csr_wbit),
                .o_dbg_csr_rbit    (dbg_csr_rbit[i]),

                .wrck      (mbist_wrck),
                .wrstn     (mbist_wrstn),
                .select_wir(mbist_select_wir),
                .capture_wr(mbist_capture_wr),
                .shift_wr  (mbist_shift_wr),
                .update_wr (mbist_update_wr),
                .wsi       (mbist_ws[i]),
                .wso       (mbist_ws[i+1])
            );
        end
    endgenerate

    // -- SBUS crossbar --------------------------------------------------------
    sbus_xbar #(
        .N      (NUM_MASTERS),
        .PRESENT(SBUS_PRESENT),
        .DBG    (32'(1) << DBG_M)
    ) u_sbus_xbar (
        .clk     (clk),
        .rst_n   (rst_n_sync),
        .m_req   (sb_req),
        .m_idx   (sb_idx),
        .m_mem   (sb_mem),
        .m_gnt   (sb_gnt),
        .m_err   (sb_err),
        .m_tx_vld(sb_tx_vld),
        .m_tx    (sb_tx),
        .m_rx_vld(sb_rx_vld),
        .m_rx    (sb_rx),
        .s_rx_vld(sb_s_rx_vld),
        .s_rx    (sb_s_rx),
        .s_tx_vld(sb_s_tx_vld),
        .s_tx    (sb_s_tx),
        .s_dbg   (sb_s_dbg)
    );

    generate
        for (i = 0; i < 32; i = i + 1) begin : gen_sbus_off
            if (!SBUS_PRESENT[i]) begin : g_off
                assign sb_s_tx_vld[i] = 1'b0;
                assign sb_s_tx[i]     = 1'b0;
            end
        end
    endgenerate

    // -- GPIO ports -----------------------------------------------------------
    gpio #(
        .GPIO_NUM(32),
        .INIT_ALT(32'h0000_00FC),
        .INIT_PU (32'h4000_00C4)
    ) u_gpioa (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[GPIOA_IDX]),
        .rx    (sb_s_rx[GPIOA_IDX]),
        .tx_vld(sb_s_tx_vld[GPIOA_IDX]),
        .tx    (sb_s_tx[GPIOA_IDX]),

        .alt_in_o (gpio_a_alt_in),
        .alt_out_i (gpio_a_alt_out),
        .alt_dir_i (gpio_a_alt_dir),

        .io_out_o (gpio_a_out),
        .io_dir_o (gpio_a_dir),
        .io_in_i  (gpio_a_in),
        .io_pu_o  (gpio_a_pu),
        .io_pd_o  (gpio_a_pd),
        .io_slew_o(gpio_a_slew),
        .io_schmit_o(gpio_a_schmit),

        .io_alt_o(gpio_a_alt),
        .irq_o   (gpio_a_irq)
    );

    gpio #(
        .GPIO_NUM(GPIOB_NUM)
    ) u_gpiob (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[GPIOB_IDX]),
        .rx    (sb_s_rx[GPIOB_IDX]),
        .tx_vld(sb_s_tx_vld[GPIOB_IDX]),
        .tx    (sb_s_tx[GPIOB_IDX]),

        .alt_in_o (gpio_b_alt_in),
        .alt_out_i (gpio_b_alt_out),
        .alt_dir_i (gpio_b_alt_dir),

        .io_out_o (gpio_b_out),
        .io_dir_o (gpio_b_dir),
        .io_in_i  (gpio_b_in),
        .io_pu_o  (gpio_b_pu),
        .io_pd_o  (gpio_b_pd),
        .io_slew_o(gpio_b_slew),
        .io_schmit_o(gpio_b_schmit),

        .io_alt_o(gpio_b_alt),
        .irq_o   (gpio_b_irq)
    );

    // -- System control and core memories -------------------------------------
`ifndef WDT_PRE_BITS
`define WDT_PRE_BITS 16
`endif
    logic wdt_irq;
    sysctl #(
        .NUM_CORES(NUM_PROC_CORES),
        .PRE_BITS (`WDT_PRE_BITS)
    ) u_sysctl (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[SYSCTL_IDX]),
        .rx    (sb_s_rx[SYSCTL_IDX]),
        .tx_vld(sb_s_tx_vld[SYSCTL_IDX]),
        .tx    (sb_s_tx[SYSCTL_IDX]),

        .core_run (core_run),
        .core_held(dbg_in_reset),

        .rst_n_por(rst_n_por),
        .halted   (|dbg_halted),
        .ndmreset (dbg_ndmreset),
        .irq_wdt  (wdt_irq),
        .wdt_rst  (wdt_rst)
    );

    coremem #(
        .NUM_CORES(NUM_PROC_CORES),
        .MEMSIZE  (memsize)
    ) u_coremem (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[COREMEM_IDX]),
        .rx    (sb_s_rx[COREMEM_IDX]),
        .tx_vld(sb_s_tx_vld[COREMEM_IDX]),
        .tx    (sb_s_tx[COREMEM_IDX]),

        .core_held(dbg_in_reset),
        .hold    (dbg_cm_req),
        .cm_sel  (coremem_sel),
        .cm_we   (coremem_we),
        .cm_adr  (coremem_adr),
        .cm_wdat (coremem_wdat),
        .cm_rdat (cm_rdat)
    );

    // -- Programmable state machines ------------------------------------------
    localparam integer PSM0_PINS = 16;
    localparam integer PSM1_PINS = 8;
    localparam integer PSM_SRAM_COLMUX = 2;
    localparam integer PSM_FIFO_COLMUX = 1;
    logic [PSM0_PINS-1:0] psm0_o_rise, psm0_o_fall, psm0_oe, psm0_i_rise, psm0_i_fall;
    logic [PSM1_PINS-1:0] psm1_o_rise, psm1_o_fall, psm1_oe, psm1_i_rise, psm1_i_fall;

    psm_mem #(
        .NUM_PINS   (PSM0_PINS),
        .INST_ID    (NUM_PROC_CORES + 1),
        .SRAM_COLMUX(PSM_SRAM_COLMUX),
        .SRAM_FIFO_COLMUX(PSM_FIFO_COLMUX)
    ) u_psm0 (
        .clk  (clk),
        .rst_n(rst_n_sync),

        .psm_rx_vld(sb_s_rx_vld[PSM0_IDX]),
        .psm_rx    (sb_s_rx[PSM0_IDX]),
        .psm_tx_vld(sb_s_tx_vld[PSM0_IDX]),
        .psm_tx    (sb_s_tx[PSM0_IDX]),
        .reg_rx_vld(sb_s_rx_vld[PSM0_BR_IDX]),
        .reg_rx    (sb_s_rx[PSM0_BR_IDX]),
        .reg_tx_vld(sb_s_tx_vld[PSM0_BR_IDX]),
        .reg_tx    (sb_s_tx[PSM0_BR_IDX]),
        .mem_rx_vld(sb_s_rx_vld[PSM0_MEM_IDX]),
        .mem_rx    (sb_s_rx[PSM0_MEM_IDX]),
        .mem_tx_vld(sb_s_tx_vld[PSM0_MEM_IDX]),
        .mem_tx    (sb_s_tx[PSM0_MEM_IDX]),

        .irq_o(psm0_irq),

        .pin_o_rise(psm0_o_rise),
        .pin_o_fall(psm0_o_fall),
        .pin_oe    (psm0_oe),
        .pin_i_rise(psm0_i_rise),
        .pin_i_fall(psm0_i_fall),

        .wrck      (mbist_wrck),
        .wrstn     (mbist_wrstn),
        .select_wir(mbist_select_wir),
        .capture_wr(mbist_capture_wr),
        .shift_wr  (mbist_shift_wr),
        .update_wr (mbist_update_wr),
        .wsi       (mbist_ws[NUM_PROC_CORES+1]),
        .wso       (mbist_ws[NUM_PROC_CORES+2])
    );

    psm_mem #(
        .NUM_PINS   (PSM1_PINS),
        .INST_ID    (NUM_PROC_CORES + 4),
        .WITH_DBG   (1'b0),
        .SRAM_COLMUX(PSM_SRAM_COLMUX),
        .SRAM_FIFO_COLMUX(PSM_FIFO_COLMUX)
    ) u_psm1 (
        .clk  (clk),
        .rst_n(rst_n_sync),

        .psm_rx_vld(sb_s_rx_vld[PSM1_IDX]),
        .psm_rx    (sb_s_rx[PSM1_IDX]),
        .psm_tx_vld(sb_s_tx_vld[PSM1_IDX]),
        .psm_tx    (sb_s_tx[PSM1_IDX]),
        .reg_rx_vld(sb_s_rx_vld[PSM1_BR_IDX]),
        .reg_rx    (sb_s_rx[PSM1_BR_IDX]),
        .reg_tx_vld(sb_s_tx_vld[PSM1_BR_IDX]),
        .reg_tx    (sb_s_tx[PSM1_BR_IDX]),
        .mem_rx_vld(sb_s_rx_vld[PSM1_MEM_IDX]),
        .mem_rx    (sb_s_rx[PSM1_MEM_IDX]),
        .mem_tx_vld(sb_s_tx_vld[PSM1_MEM_IDX]),
        .mem_tx    (sb_s_tx[PSM1_MEM_IDX]),

        .irq_o(psm1_irq),

        .pin_o_rise(psm1_o_rise),
        .pin_o_fall(psm1_o_fall),
        .pin_oe    (psm1_oe),
        .pin_i_rise(psm1_i_rise),
        .pin_i_fall(psm1_i_fall),

        .wrck      (mbist_wrck),
        .wrstn     (mbist_wrstn),
        .select_wir(mbist_select_wir),
        .capture_wr(mbist_capture_wr),
        .shift_wr  (mbist_shift_wr),
        .update_wr (mbist_update_wr),
        .wsi       (mbist_ws[NUM_PROC_CORES+2]),
        .wso       (mbist_ws[NUM_PROC_CORES+3])
    );

    // -- Shared memory and boot ROM -------------------------------------------
    gram #(
        .INST_ID(NUM_PROC_CORES + 7)
    ) u_gram (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[GRAM_IDX]),
        .rx    (sb_s_rx[GRAM_IDX]),
        .tx_vld(sb_s_tx_vld[GRAM_IDX]),
        .tx    (sb_s_tx[GRAM_IDX]),

        .wrck      (mbist_wrck),
        .wrstn     (mbist_wrstn),
        .select_wir(mbist_select_wir),
        .capture_wr(mbist_capture_wr),
        .shift_wr  (mbist_shift_wr),
        .update_wr (mbist_update_wr),
        .wsi       (mbist_ws[NUM_PROC_CORES+3]),
        .wso       (mbist_ws[NUM_PROC_CORES+4])
    );

    rom_sbus #(
        .INST_ID(NUM_PROC_CORES)
    ) u_boot_rom (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[ROM_IDX]),
        .rx    (sb_s_rx[ROM_IDX]),
        .tx_vld(sb_s_tx_vld[ROM_IDX]),
        .tx    (sb_s_tx[ROM_IDX]),

        .wrck      (mbist_wrck),
        .wrstn     (mbist_wrstn),
        .select_wir(mbist_select_wir),
        .capture_wr(mbist_capture_wr),
        .shift_wr  (mbist_shift_wr),
        .update_wr (mbist_update_wr),
        .wsi       (mbist_ws[NUM_PROC_CORES]),
        .wso       (mbist_ws[NUM_PROC_CORES+1]),
        .mbist_mode(rom_mbist)
    );

    // -- Mailbox --------------------------------------------------------------
    mailbox #(
        .NUM_CORES(NUM_PROC_CORES)
    ) u_mailbox (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[MBOX_IDX]),
        .rx    (sb_s_rx[MBOX_IDX]),
        .tx_vld(sb_s_tx_vld[MBOX_IDX]),
        .tx    (sb_s_tx[MBOX_IDX]),
        .dbg   (sb_s_dbg[MBOX_IDX]),

        .irq_o(mbox_irq)
    );

    logic [2:0] mbox_src;
    assign mbox_src = 3'(mbox_irq[MBOX_IRQS-1:0]);

    // -- UART, timer, SPI, I2C and DMA ----------------------------------------
    logic uart_txd, uart_rxd, uart_irq_rx, uart_irq_tx, uart_rxv, uart_txe;
    uart u_uart (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[UART_IDX]),
        .rx    (sb_s_rx[UART_IDX]),
        .tx_vld(sb_s_tx_vld[UART_IDX]),
        .tx    (sb_s_tx[UART_IDX]),
        .dbg   (sb_s_dbg[UART_IDX]),

        .txd   (uart_txd),
        .rxd   (uart_rxd),
        .irq_rx(uart_irq_rx),
        .irq_tx(uart_irq_tx),
        .rxv   (uart_rxv),
        .txe   (uart_txe)
    );

    logic [7:0] timer0_out;
    logic [7:0] timer0_in;
    logic       timer0_time_irq;
    generate
        if (WITH_TIMER) begin : g_timer0
        timer #(
            .W  (16),
            .CH (4),
            .NIN(8)
        ) u_timer0 (
            .clk_i(clk),
            .rst_n(rst_n_sync),

            .rx_vld(sb_s_rx_vld[TIMER0_IDX]),
            .rx    (sb_s_rx[TIMER0_IDX]),
            .tx_vld(sb_s_tx_vld[TIMER0_IDX]),
            .tx    (sb_s_tx[TIMER0_IDX]),

            .timer_out(timer0_out),
            .timer_in (timer0_in),
            .irq_o    (timer0_irq),
            .irq_time (timer0_time_irq)
        );
        end else begin : g_no_timer0
            assign timer0_out = '0;
            assign timer0_irq = '0;
            assign timer0_time_irq = 1'b0;
            logic _unused_timer;
            assign _unused_timer = &{1'b0, timer0_in};
        end
    endgenerate

    logic spi_sck, spi_mosi, spi_miso, spi_cs_n, spi_irq, spi_busy;
    spi u_spi (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[SPI_IDX]),
        .rx    (sb_s_rx[SPI_IDX]),
        .tx_vld(sb_s_tx_vld[SPI_IDX]),
        .tx    (sb_s_tx[SPI_IDX]),

        .sck (spi_sck),
        .mosi(spi_mosi),
        .cs_n(spi_cs_n),
        .miso(spi_miso),
        .irq (spi_irq),
        .busy(spi_busy)
    );

    logic i2c_scl_oe, i2c_sda_oe, i2c_scl_i, i2c_sda_i, i2c_irq, i2c_busy;
    i2c u_i2c (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[I2C_IDX]),
        .rx    (sb_s_rx[I2C_IDX]),
        .tx_vld(sb_s_tx_vld[I2C_IDX]),
        .tx    (sb_s_tx[I2C_IDX]),

        .scl_oe(i2c_scl_oe),
        .sda_oe(i2c_sda_oe),
        .scl_i (i2c_scl_i),
        .sda_i (i2c_sda_i),
        .irq   (i2c_irq),
        .busy  (i2c_busy)
    );

    logic [1:0] dma_irq;
    dma #(
        .OWN_IDX(4'(DMA_IDX))
    ) u_dma (
        .clk_i(clk),
        .rst_n(rst_n_sync),

        .rx_vld(sb_s_rx_vld[DMA_IDX]),
        .rx    (sb_s_rx[DMA_IDX]),
        .tx_vld(sb_s_tx_vld[DMA_IDX]),
        .tx    (sb_s_tx[DMA_IDX]),

        .m_req   (sb_req[DMA_M]),
        .m_idx   (sb_idx[DMA_M]),
        .m_mem   (sb_mem[DMA_M]),
        .m_gnt   (sb_gnt[DMA_M]),
        .m_err   (sb_err[DMA_M]),
        .m_tx_vld(sb_tx_vld[DMA_M]),
        .m_tx    (sb_tx[DMA_M]),
        .m_rx_vld(sb_rx_vld[DMA_M]),
        .m_rx    (sb_rx[DMA_M]),

        .trig({!i2c_busy, !spi_busy, uart_txe, uart_rxv}),
        .irq (dma_irq)
    );

    // -- Interrupt serialiser -------------------------------------------------
    logic [ 4:0] irq_cnt;
    logic [31:0] irq_sreg;
    always_ff @(posedge clk or negedge rst_n_sync) begin
        if (!rst_n_sync) begin
            irq_cnt  <= '0;
            irq_sreg <= '0;
            irq_sof  <= 1'b0;
        end else begin
            irq_cnt <= irq_cnt + 5'd1;
            irq_sof <= (irq_cnt == 5'd31);
            if (irq_cnt == 5'd31) begin
                irq_sreg <= {2'b00, dma_irq, i2c_irq, spi_irq, 2'b00, gpio_b_irq, gpio_a_irq,
                             mbox_src, psm1_irq, psm0_irq, wdt_irq,
                             timer0_time_irq, uart_irq_tx, uart_irq_rx, timer0_irq, 1'b0};
            end else begin
                irq_sreg <= {1'b0, irq_sreg[31:1]};
            end
        end
    end
    assign irq_ser = irq_sreg[0];

    // -- Pin multiplexing and IO blocks ---------------------------------------
    localparam integer PSM0_PAD = 30;
    localparam integer PSM1_PAD = 2;
    logic [JTAG_PAD-1:0] iob_out, iob_out_fall, iob_dir, iob_in, iob_in_fall, iob_alt;
    assign iob_alt = {gpio_b_alt, gpio_a_alt};

    always_comb begin
        iob_out      = {gpio_b_out, gpio_a_out};
        iob_out_fall = {gpio_b_out, gpio_a_out};
        iob_dir      = {gpio_b_dir, gpio_a_dir};
        for (int n = 0; n < PSM0_PINS; n++) begin
            if (iob_alt[PSM0_PAD+n]) begin
                iob_out[PSM0_PAD+n]      = psm0_o_rise[n];
                iob_out_fall[PSM0_PAD+n] = psm0_o_fall[n];
                iob_dir[PSM0_PAD+n]      = psm0_oe[n];
            end
        end
        for (int n = 0; n < PSM1_PINS; n++) begin
            if (iob_alt[PSM1_PAD+n]) begin
                iob_out[PSM1_PAD+n]      = psm1_o_rise[n];
                iob_out_fall[PSM1_PAD+n] = psm1_o_fall[n];
                iob_dir[PSM1_PAD+n]      = psm1_oe[n];
            end
        end
    end

    assign psm0_i_rise = iob_in[PSM0_PAD+:PSM0_PINS];
    assign psm0_i_fall = iob_in_fall[PSM0_PAD+:PSM0_PINS];
    assign psm1_i_rise = iob_in[PSM1_PAD+:PSM1_PINS];
    assign psm1_i_fall = iob_in_fall[PSM1_PAD+:PSM1_PINS];

    generate
        for (i = 0; i < JTAG_PAD; i = i + 1) begin : gen_iob
            io_cell u_iob (
`ifdef USE_POWER_PINS
                .VDD   (VDD),
                .VSS   (VSS),
`endif
                .clk   (clk),
                .rst_n (rst_n_sync),
                .o_rise(iob_out[i]),
                .o_fall(iob_out_fall[i]),
                .oe    (iob_dir[i]),
                .i_rise(iob_in[i]),
                .i_fall(iob_in_fall[i]),
                .pad_a (bidir_out[i]),
                .pad_oe(bidir_oe[i]),
                .pad_y (bidir_in[i])
            );
        end
    endgenerate

    logic _unused_iob;
    assign _unused_iob = &{1'b0, iob_in_fall[JTAG_PAD-1:PSM0_PAD+PSM0_PINS],
                           iob_in_fall[PSM0_PAD-1:PSM1_PAD+PSM1_PINS], iob_in_fall[PSM1_PAD-1:0]};

    // -- GPIO and JTAG pad assignment -----------------------------------------
    assign gpio_a_in = iob_in[31:0];
    assign gpio_b_in = iob_in[JTAG_PAD-1:32];

    assign bidir_ie[JTAG_PAD-1:0] = ~bidir_oe[JTAG_PAD-1:0];
    assign bidir_pd[JTAG_PAD-1:0] = {gpio_b_pd, gpio_a_pd};
    assign bidir_pu[JTAG_PAD-1:0] = {gpio_b_pu, gpio_a_pu};
    assign bidir_sl[JTAG_PAD-1:0] = {gpio_b_slew, gpio_a_slew};
    assign bidir_cs[JTAG_PAD-1:0] = {gpio_b_schmit, gpio_a_schmit};

    assign jtag_tckc   = bidir_in[JTAG_PAD+0];
    assign jtag_tmsc_i = bidir_in[JTAG_PAD+1];

    assign bidir_out[NUM_BIDIR_PADS-1:JTAG_PAD] = {jtag_tmsc_o, 1'b0};
    assign bidir_oe [NUM_BIDIR_PADS-1:JTAG_PAD] = {jtag_tmsc_oe, 1'b0};
    assign bidir_ie [NUM_BIDIR_PADS-1:JTAG_PAD] = {~jtag_tmsc_oe, 1'b1};
    assign bidir_cs [NUM_BIDIR_PADS-1:JTAG_PAD] = 2'b11;
    assign bidir_sl [NUM_BIDIR_PADS-1:JTAG_PAD] = 2'b00;
    assign bidir_pu [NUM_BIDIR_PADS-1:JTAG_PAD] = 2'b10;
    assign bidir_pd [NUM_BIDIR_PADS-1:JTAG_PAD] = 2'b01;

    logic _unused_jtag;
    assign _unused_jtag = &{1'b0, jtag_tdo_oe, jtag_online, mbist_tck_sel};

    // -- Alternate functions --------------------------------------------------
    always_comb begin
        gpio_a_alt_out = {2'd0, spi_cs_n, 1'b0, spi_mosi, spi_sck, 8'd0, timer0_out, 8'd0,
                          1'b0, uart_txd};
        gpio_a_alt_dir = {2'd0, 1'b1, 1'b0, 1'b1, 1'b1, 8'd0, 8'hff, 8'd0, 1'b0, 1'b1};
        gpio_b_alt_out = '0;
        gpio_b_alt_dir = '0;
        gpio_b_alt_dir[14] = i2c_scl_oe;
        gpio_b_alt_dir[15] = i2c_sda_oe;
    end
    assign timer0_in = gpio_a_alt_in[25:18];
    assign uart_rxd = gpio_a_alt_in[1] | !gpio_a_alt[1];
    assign spi_miso = gpio_a_alt_in[28];
    assign i2c_scl_i = gpio_b_alt_in[14] | !gpio_b_alt[14];
    assign i2c_sda_i = gpio_b_alt_in[15] | !gpio_b_alt[15];

    logic _unused_alt;
    assign _unused_alt = &{1'b0, gpio_a_alt_in[31:29], gpio_a_alt_in[27:26],
                          gpio_a_alt_in[17:2], gpio_a_alt_in[0],
                          gpio_b_alt_in[GPIOB_NUM-1:16], gpio_b_alt_in[13:0]};

endmodule

`default_nettype wire

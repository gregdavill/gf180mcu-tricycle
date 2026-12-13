`timescale 1ns / 1ns
`default_nettype none

module core_wave_tb;
    logic clk = 1'b0, rst_n = 1'b0;
    always #10 clk = ~clk;
    int scen = 0;

    logic run = 1'b0;
    logic cm_sel = 1'b0, cm_we = 1'b0;
    logic [8:0] cm_adr = '0;
    logic [7:0] cm_wdat = '0, cm_rdat;

    logic        src5 = 1'b0;
    logic [ 4:0] irq_cnt;
    logic [31:0] irq_sreg;
    logic        irq_sof;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            irq_cnt  <= '0;
            irq_sreg <= '0;
            irq_sof  <= 1'b0;
        end else begin
            irq_cnt <= irq_cnt + 5'd1;
            irq_sof <= (irq_cnt == 5'd31);
            if (irq_cnt == 5'd31) irq_sreg <= {26'd0, src5, 5'd0};
            else irq_sreg <= {1'b0, irq_sreg[31:1]};
        end
    end
    wire irq_ser = irq_sreg[0];

    logic m_req, m_mem, m_gnt, m_err, m_tx_vld, m_tx, m_rx_vld, m_rx;
    logic [3:0] m_idx;

    proc_wrapper #(
        .INST_ID(0),
        .HARTID (0),
        .RESET_PC(32'h0000_0000)
    ) u_core (
        .i_clk(clk), .i_rst(rst_n), .i_run(run), .i_rom_mbist(1'b0),
        .i_irq_ser(irq_ser), .i_irq_sof(irq_sof),
        .sb_req(m_req), .sb_idx(m_idx), .sb_mem(m_mem), .sb_gnt(m_gnt), .sb_err(m_err),
        .sb_tx_vld(m_tx_vld), .sb_tx(m_tx), .sb_rx_vld(m_rx_vld), .sb_rx(m_rx),
        .i_cm_sel(cm_sel), .i_cm_we(cm_we), .i_cm_adr(cm_adr), .i_cm_wdat(cm_wdat),
        .o_cm_rdat(cm_rdat),
        .i_dbg_rst(1'b1), .i_dbg_x0real(1'b0), .i_dbg_hartreset(1'b0), .i_dbg_haltreq(1'b0),
        .i_dbg_resumereq(1'b0), .i_dbg_resethaltreq(1'b0), .o_dbg_halted(), .o_dbg_reset(),
        .o_dbg_pc(), .i_dbg_exec(1'b0), .i_dbg_inj_rdt(32'd0), .o_dbg_inj_beat2(),
        .i_dbg_csr_req(1'b0), .i_dbg_csr_we(1'b0), .i_dbg_csr_addr(4'd0), .i_dbg_csr_pos(5'd0),
        .i_dbg_csr_wbit(1'b0), .o_dbg_csr_rbit(),
        .wrck(1'b0), .wrstn(1'b0), .select_wir(1'b0), .capture_wr(1'b0), .shift_wr(1'b0),
        .update_wr(1'b0), .wsi(1'b0), .wso()
    );

    logic m_req_a[1], m_mem_a[1], m_gnt_a[1], m_err_a[1], m_tx_vld_a[1], m_tx_a[1];
    logic m_rx_vld_a[1], m_rx_a[1];
    logic [3:0] m_idx_a[1];
    logic s_rx_vld[32], s_rx[32], s_tx_vld[32], s_tx[32];
    assign m_req_a[0] = m_req;
    assign m_idx_a[0] = m_idx;
    assign m_mem_a[0] = m_mem;
    assign m_tx_vld_a[0] = m_tx_vld;
    assign m_tx_a[0] = m_tx;
    assign m_gnt = m_gnt_a[0];
    assign m_err = m_err_a[0];
    assign m_rx_vld = m_rx_vld_a[0];
    assign m_rx = m_rx_a[0];

    sbus_xbar #(
        .N(1),
        .PRESENT(32'b10)
    ) u_xbar (
        .clk, .rst_n,
        .m_req(m_req_a), .m_idx(m_idx_a), .m_mem(m_mem_a), .m_gnt(m_gnt_a), .m_err(m_err_a),
        .m_tx_vld(m_tx_vld_a), .m_tx(m_tx_a), .m_rx_vld(m_rx_vld_a), .m_rx(m_rx_a),
        .s_rx_vld, .s_rx, .s_tx_vld, .s_tx
    );
    for (genvar s = 0; s < 32; s++) begin : t_off
        if (s != 1) begin : g
            assign s_tx_vld[s] = 1'b0;
            assign s_tx[s] = 1'b0;
        end
    end

    logic p_stb, p_we, p_ack, p_wbeat, p_d, p_rbeat;
    logic [3:0] p_sel;
    logic [11:0] p_adr;
    logic [4:0] p_bidx;
    logic [31:0] p_wdat, p_rdat;
    logic [31:0] p_regs[4];
    sbus_port #(.AW(10), .DW(32)) u_port (
        .clk, .rst_n,
        .rx_vld(s_rx_vld[1]), .rx(s_rx[1]), .tx_vld(s_tx_vld[1]), .tx(s_tx[1]),
        .stb(p_stb), .we(p_we), .sel(p_sel), .adr(p_adr), .wbeat(p_wbeat), .d(p_d),
        .rbeat(p_rbeat), .bidx(p_bidx), .rsp_end(), .ack(p_ack), .err(1'b0), .q(p_rdat[p_bidx])
    );
    always_ff @(posedge clk) if (p_wbeat) p_wdat <= {p_d, p_wdat[31:1]};
    initial begin
        p_regs[0] = 32'h0;
        p_regs[1] = 32'h1234_5678;
        p_regs[2] = 32'h0;
        p_regs[3] = 32'h0;
    end
    always @(posedge clk or negedge rst_n)
        if (!rst_n) p_ack <= 1'b0;
        else begin
            p_ack <= p_stb && !p_ack;
            if (p_stb && !p_ack) begin
                p_rdat <= p_regs[p_adr[3:2]];
                if (p_we) begin
                    p_regs[p_adr[3:2]] <= p_wdat;
                    if (p_adr[3:2] == 2'd0) src5 <= p_wdat[0];
                end
            end
        end

    wire        wb_stb = u_core.wb_stb;
    wire [31:0] wb_adr = u_core.wb_adr;
    wire        wb_we = u_core.wb_we;
    wire        wb_ack = u_core.wb_ack;
    wire        wb_sh = u_core.wb_sh;
    wire        wb_sd = u_core.wb_sd;
    wire        wb_sq = u_core.wb_dat[0];
    wire        irq = u_core.c_irq;
    wire        mtip_take = u_core.u_proc.i_timer_irq;
    wire [31:0] ibus_adr = u_core.u_proc.servile.cpu_ibus_adr;
    wire        ibus_cyc = u_core.u_proc.servile.cpu_ibus_cyc;
    wire [8:0]  sram_raddr = u_core.sram_raddr;
    wire        sram_ren = u_core.sram_ren;

    logic [7:0] prog[512];
    initial begin
`ifdef VCD
        $dumpfile(`VCD);
`else
        $dumpfile("core.vcd");
`endif
        $dumpvars(0, core_wave_tb);
        for (int k = 0; k < 512; k++) prog[k] = 8'h00;
        $readmemh(`PROG, prog);
        repeat (3) @(posedge clk);
        rst_n <= 1'b1;
        repeat (4) @(posedge clk);
        for (int k = 0; k < 512; k++) begin
            cm_sel  <= 1'b1;
            cm_we   <= 1'b1;
            cm_adr  <= 9'(k);
            cm_wdat <= prog[k];
            @(posedge clk);
        end
        cm_sel <= 1'b0;
        cm_we  <= 1'b0;
        repeat (4) @(posedge clk);
        scen <= 1;
        run  <= 1'b1;
        wait (ibus_cyc && ibus_adr == 32'h2C);
        repeat (50) @(posedge clk);
        scen <= 2;
        src5 <= 1'b1;
        wait (ibus_cyc && ibus_adr == 32'h40);
        repeat (200) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

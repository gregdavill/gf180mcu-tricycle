`timescale 1ns / 1ps
`default_nettype none

module dma_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    logic rx_vld = 0, rx = 0;
    wire  tx_vld, tx;

    logic       m_req[1], m_mem[1], m_gnt[1], m_err[1], m_tx_vld[1], m_tx[1], m_rx_vld[1], m_rx[1];
    logic [3:0] m_idx[1];
    logic       s_rx_vld[32], s_rx[32], s_tx_vld[32], s_tx[32];
    localparam logic [31:0] PRESENT = 32'h0000_0002;

    sbus_xbar #(.N(1), .PRESENT(PRESENT)) u_xbar (
        .clk, .rst_n,
        .m_req, .m_idx, .m_mem, .m_gnt, .m_err, .m_tx_vld, .m_tx, .m_rx_vld, .m_rx,
        .s_rx_vld, .s_rx, .s_tx_vld, .s_tx
    );
    for (genvar k = 0; k < 32; k++) begin : g_off
        if (!PRESENT[k]) begin : g
            assign s_tx_vld[k] = 0;
            assign s_tx[k] = 0;
        end
    end

    wire wso;
    gram #(.INST_ID(10)) u_gram (
        .clk_i(clk), .rst_n,
        .rx_vld(s_rx_vld[1]), .rx(s_rx[1]), .tx_vld(s_tx_vld[1]), .tx(s_tx[1]),
        .wrck(1'b0), .wrstn(1'b0), .select_wir(1'b0), .capture_wr(1'b0),
        .shift_wr(1'b0), .update_wr(1'b0), .wsi(1'b0), .wso
    );

    logic [4:1] trig = 0;
    wire  [1:0] irq;
    dma #(.OWN_IDX(4'd13)) dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .m_req(m_req[0]), .m_idx(m_idx[0]), .m_mem(m_mem[0]), .m_gnt(m_gnt[0]), .m_err(m_err[0]),
        .m_tx_vld(m_tx_vld[0]), .m_tx(m_tx[0]), .m_rx_vld(m_rx_vld[0]), .m_rx(m_rx[0]),
        .trig, .irq
    );

    wire       en0 = dut.en[0], done0 = dut.done[0], irq0 = irq[0], trig2 = trig[2];
    wire       mreq = m_req[0], mgnt = m_gnt[0], mtxv = m_tx_vld[0], mtx = m_tx[0];
    wire       mrxv = m_rx_vld[0], mrx = m_rx[0];
    wire [3:0] midx = m_idx[0];
    wire [2:0] st = dut.state;
    wire [5:0] beat = dut.beat;
    wire [15:0] cnt0 = dut.cnt[0];
    wire [29:0] src0 = dut.src[0], dst0 = dut.dst[0];

    task automatic access(input bit w, input logic [11:0] a, input logic [3:0] s,
                          input logic [31:0] dat, output logic [31:0] r);
        logic [14:0] hdr;
        hdr = {a[11:2], s, w};
        for (int i = 0; i < 15 + (w ? 32 : 0); i++) begin
            rx_vld <= 1'b1;
            rx     <= i < 15 ? hdr[i] : dat[i-15];
            @(posedge clk);
        end
        rx_vld <= 1'b0;
        rx     <= 1'b0;
        r = 0;
        @(posedge clk);
        while (!tx_vld) @(posedge clk);
        for (int i = 0; tx_vld; i++) begin
            if (i < 32) r[i] = tx;
            @(posedge clk);
        end
    endtask

    always @(posedge clk) if (st == 3'd7 && mrxv) trig[2] <= 1'b0;

    logic [31:0] r;
    initial begin
        $dumpfile(`VCD);
        $dumpvars(0, dma_tb);
        u_gram.g_mem[0].u_mem.u_mem.g_mem.u_mem.mem[0] = 8'h0D;
        u_gram.g_mem[1].u_mem.u_mem.g_mem.u_mem.mem[0] = 8'hF0;
        u_gram.g_mem[2].u_mem.u_mem.g_mem.u_mem.mem[0] = 8'hFE;
        u_gram.g_mem[3].u_mem.u_mem.g_mem.u_mem.mem[0] = 8'hCA;
        repeat (2) @(posedge clk);
        rst_n <= 1;
        repeat (2) @(posedge clk);
        access(1, 12'h000, 4'hF, 32'h4000_1000, r);
        access(1, 12'h004, 4'hF, 32'h4000_1010, r);
        access(1, 12'h008, 4'hF, 32'd1, r);
        access(1, 12'h00C, 4'hF, 32'h57, r);
        repeat (6) @(posedge clk);
        trig[2] <= 1'b1;
        while (!irq[0]) @(posedge clk);
        repeat (6) @(posedge clk);
        access(0, 12'h010, 4'hF, 32'h0, r);
        if (r !== 32'h2) $display("ERROR: STATUS %h", r);
        if (u_gram.g_mem[3].u_mem.u_mem.g_mem.u_mem.mem[4] !== 8'hCA ||
            u_gram.g_mem[0].u_mem.u_mem.g_mem.u_mem.mem[4] !== 8'h0D)
            $display("ERROR: copy");
        access(0, 12'h000, 4'hF, 32'h0, r);
        if (r !== 32'h4000_1004) $display("ERROR: SRC %h", r);
        repeat (4) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

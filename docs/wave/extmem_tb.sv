`timescale 1ns / 1ps
`default_nettype none
`ifndef TCO
`define TCO 6
`endif

module extmem_tb;
`ifdef SCEN_FL
    localparam int NP = 8;
    localparam bit DBG = 1'b0;
`else
    localparam int NP = 16;
    localparam bit DBG = 1'b1;
`endif

    logic clk = 1'b0, rst_n = 1'b0;
    initial begin
        #10 clk = 1'b1;
        forever #10 clk = ~clk;
    end

    wire p_rx_vld, p_rx, p_tx_vld, p_tx;
    wire b_rx_vld, b_rx, b_tx_vld, b_tx;
    wire m_rx_vld, m_rx, m_tx_vld, m_tx;
    sbus_drv #(.AW(10)) u_p (.clk, .rx_vld(p_rx_vld), .rx(p_rx), .tx_vld(p_tx_vld), .tx(p_tx));
    sbus_drv #(.AW(10)) u_b (.clk, .rx_vld(b_rx_vld), .rx(b_rx), .tx_vld(b_tx_vld), .tx(b_tx));
    sbus_drv #(.AW(22)) u_m (.clk, .rx_vld(m_rx_vld), .rx(m_rx), .tx_vld(m_tx_vld), .tx(m_tx));

    logic [NP-1:0] o_rise, o_fall, oe, i_rise, i_fall;
    logic [1:0] irq;

    psm_mem #(
        .NUM_PINS(NP), .INST_ID(4), .WITH_DBG(DBG),
        .SRAM_COLMUX(2), .SRAM_FIFO_COLMUX(1)
    ) u_psm (
        .clk, .rst_n,
        .psm_rx_vld(p_rx_vld), .psm_rx(p_rx), .psm_tx_vld(p_tx_vld), .psm_tx(p_tx),
        .reg_rx_vld(b_rx_vld), .reg_rx(b_rx), .reg_tx_vld(b_tx_vld), .reg_tx(b_tx),
        .mem_rx_vld(m_rx_vld), .mem_rx(m_rx), .mem_tx_vld(m_tx_vld), .mem_tx(m_tx),
        .irq_o(irq),
        .pin_o_rise(o_rise), .pin_o_fall(o_fall), .pin_oe(oe),
        .pin_i_rise(i_rise), .pin_i_fall(i_fall),
        .wrck(1'b0), .wrstn(1'b0), .select_wir(1'b0), .capture_wr(1'b0),
        .shift_wr(1'b0), .update_wr(1'b0), .wsi(1'b0), .wso()
    );

    logic [NP-1:0] pad_a, pad_oe, f_q, fall_n;
    wire  [NP-1:0] pad;
    always_ff @(posedge clk) begin
        pad_a  <= o_rise;
        f_q    <= o_fall;
        pad_oe <= oe;
        i_rise <= pad;
        i_fall <= fall_n;
    end
    always_ff @(negedge clk) begin
        pad_a  <= f_q;
        fall_n <= pad;
    end
    for (genvar n = 0; n < NP; n++) begin : g_pad
        assign pad[n] = pad_oe[n] ? pad_a[n] : 1'bz;
    end

    pullup (pad[0]);
    wire cs_n = pad[0];
    wire sck  = pad[1];

    task automatic preg(input logic [11:0] a, input logic [31:0] d);
        u_p.wr(24'(a), d);
    endtask

    logic [31:0] prog[128];
    logic [31:0] r;
    int          nw;
    logic [7:0] mem[4096];
    logic [7:0] op;
    logic [23:0] addr;
    int          n, k;
    logic [7:0]  b;

    function automatic logic [31:0] word(input int a);
        return {mem[a+3], mem[a+2], mem[a+1], mem[a]};
    endfunction

`ifdef SCEN_FL
    logic miso = 1'bz;
    initial for (int i = 0; i < 4096; i++) mem[i] = 8'((i * 37 + 5) & 8'hFF);
    always @(negedge cs_n) begin
        n = 0;
        op = 0;
        addr = 0;
    end
    always @(posedge cs_n) #`TCO miso = 1'bz;
    always @(posedge sck) if (!cs_n) begin
        if (n < 8) op = {op[6:0], pad[2]};
        else if (n < 32) addr = {addr[22:0], pad[2]};
        n++;
    end
    always @(negedge sck) if (!cs_n && op == 8'h03 && n >= 32) begin
        k = n - 32;
        b = mem[(addr + k / 8) % 4096];
        #`TCO miso = b[7 - k % 8];
    end
    assign pad[3] = miso;
    for (genvar i = 6; i < NP; i++) begin : g_nc
        assign pad[i] = 1'bz;
    end

    initial begin
        $readmemh("build/flash.hex", prog);
        nw = 0;
        while (nw < 128 && prog[nw] !== 32'bx) nw++;
        $dumpfile(`VCD);
        $dumpvars(0, extmem_tb);
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        repeat (4) @(posedge clk);
        preg(12'h000, 32'h0000_0018);
        for (int i = 0; i < nw; i++) preg(12'h400 + 12'(4 * i), prog[i]);
        preg(12'h020, 32'h0010_7F00);
        preg(12'h024, 32'h0100_0003);
        preg(12'h028, 32'h0031_0C62);
        preg(12'h02C, 32'h0230_0001);
        preg(12'h054, 32'h0000_003C);
        preg(12'h05C, 32'h0000_0003);
        preg(12'h000, 32'h0000_0001);
        u_b.wr(24'h004, 32'h0000_0001);
        u_b.wr(24'h000, 32'h0000_0003);
        repeat (10) @(posedge clk);
        u_m.rd(24'h000040, r);
        if (r !== word(32'h40)) $display("FAIL: 0x40 %h, expected %h", r, word(32'h40));
        else $display("PASS: 0x40 %h", r);
        repeat (4) @(posedge clk);
        u_m.rd(24'h000044, r);
        if (r !== word(32'h44)) $display("FAIL: 0x44 %h, expected %h", r, word(32'h44));
        else $display("PASS: 0x44 %h", r);
        repeat (20) @(posedge clk);
        $finish;
    end
`else
    logic [3:0]  dq = 4'bz;
    wire  [3:0]  io = pad[5:2];
    initial for (int i = 0; i < 4096; i++) mem[i] = 8'((i * 37 + 5) & 8'hFF);
    always @(negedge cs_n) begin
        n = 0;
        op = 0;
        addr = 0;
    end
    always @(posedge cs_n) #5.5 dq = 4'bz;
    always @(posedge sck) if (!cs_n) begin
        if (n < 8) op = {op[6:0], io[0]};
        else if (n < 14) addr = {addr[19:0], io};
        else if (op == 8'h38) begin
            k = n - 14;
            if (k % 2 == 0) mem[(addr + k / 2) % 4096][7:4] = io;
            else mem[(addr + k / 2) % 4096][3:0] = io;
        end
        n++;
    end
    always @(negedge sck) if (!cs_n && op == 8'hEB && n >= 20) begin
        k = n - 20;
        b = mem[(addr + k / 2) % 4096];
        #5.5 dq = (k % 2 == 0) ? b[7:4] : b[3:0];
    end
    for (genvar i = 0; i < 4; i++) begin : g_dq
        assign pad[2+i] = dq[i];
    end
    for (genvar i = 6; i < NP; i++) begin : g_nc
        assign pad[i] = 1'b0;
    end

    initial begin
        $readmemh("build/psram.hex", prog);
        nw = 0;
        while (nw < 128 && prog[nw] !== 32'bx) nw++;
        $dumpfile(`VCD);
        $dumpvars(0, extmem_tb);
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        repeat (4) @(posedge clk);
        preg(12'h000, 32'h0000_0000);
        for (int i = 0; i < nw; i++) preg(12'h400 + 12'(4 * i), prog[i]);
        preg(12'h020, 32'h0010_7F00);
        preg(12'h024, 32'h0100_0003);
        preg(12'h028, 32'h0031_0862);
        preg(12'h02C, 32'h0230_0001);
        preg(12'h054, 32'h0000_003C);
        preg(12'h000, 32'h0000_0001);
        u_b.wr(24'h00C, 32'd128);
        u_b.wr(24'h000, 32'h0000_000B);
        repeat (10) @(posedge clk);
        u_m.wr(24'h000080, 32'hA5C3_1E87);
        repeat (40) @(posedge clk);
        u_m.rd(24'h000080, r);
        if (r !== 32'hA5C3_1E87) $display("FAIL: 0x80 %h", r);
        else $display("PASS: 0x80 %h", r);
        if (word(32'h80) !== 32'hA5C3_1E87) $display("FAIL: model %h", word(32'h80));
        else $display("PASS: model %h", word(32'h80));
        repeat (20) @(posedge clk);
        $finish;
    end
`endif
endmodule

`default_nettype wire

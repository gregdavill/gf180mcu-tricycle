`timescale 1ns / 1ps
`default_nettype none

module tb_mem #(
    parameter int AW = 10,
    parameter int WAIT = 1,
    parameter bit ERR = 1'b0
) (
    input  wire  clk,
    input  wire  rst_n,
    input  wire  rx_vld,
    input  wire  rx,
    output logic tx_vld,
    output logic tx,
    output logic rd0,
    output logic wr1
);
    logic          stb, we, wbeat, d, rbeat, ack, q;
    logic [   3:0] sel;
    logic [AW+1:0] adr;
    logic [   4:0] bidx;
    sbus_port #(.AW(AW), .DW(32)) u_port (
        .clk, .rst_n, .rx_vld, .rx, .tx_vld, .tx,
        .stb, .we, .sel, .adr, .wbeat, .d, .rbeat, .bidx, .rsp_end(),
        .ack, .err(ERR), .q
    );
    logic [31:0] mem[256];
    logic [31:0] wd;
    int          w;
    int          frames = 0;
    logic [ 4:0] acc[$];
    logic [35:0] wlog[$];
    always_ff @(posedge clk) if (wbeat) wd[bidx] <= d;
    assign q = mem[adr[9:2]][bidx];
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ack <= 0;
            w   <= 0;
            rd0 <= 0;
            wr1 <= 0;
        end else begin
            ack <= 0;
            rd0 <= 0;
            wr1 <= 0;
            if (stb && !ack) begin
                if (w == WAIT) begin
                    ack <= 1;
                    w   <= 0;
                    frames <= frames + 1;
                    acc.push_back({we, sel});
                    if (we) for (int b = 0; b < 4; b++) if (sel[b]) mem[adr[9:2]][8*b +: 8] <= wd[8*b +: 8];
                    if (we && adr[9:2] == 1) wlog.push_back({sel, wd});
                    if (!we && adr[9:2] == 0) rd0 <= 1;
                    if (we && adr[9:2] == 1) wr1 <= 1;
                end else w <= w + 1;
            end
        end
    end
endmodule

module dma_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    logic       m_req[2], m_mem[2], m_gnt[2], m_err[2], m_tx_vld[2], m_tx[2], m_rx_vld[2], m_rx[2];
    logic [3:0] m_idx[2];
    logic       s_rx_vld[32], s_rx[32], s_tx_vld[32], s_tx[32];
    localparam logic [31:0] PRESENT = 32'h0001_0428;

    assign m_req[1] = 0;
    assign m_idx[1] = 0;
    assign m_mem[1] = 0;
    assign m_tx_vld[1] = 0;
    assign m_tx[1] = 0;

    sbus_xbar #(.N(2), .PRESENT(PRESENT)) u_xbar (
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

    logic rd0, wr1;
    tb_mem #(.AW(10)) u_r10 (.clk, .rst_n, .rx_vld(s_rx_vld[10]), .rx(s_rx[10]),
                             .tx_vld(s_tx_vld[10]), .tx(s_tx[10]), .rd0(), .wr1());
    tb_mem #(.AW(22)) u_m16 (.clk, .rst_n, .rx_vld(s_rx_vld[16]), .rx(s_rx[16]),
                             .tx_vld(s_tx_vld[16]), .tx(s_tx[16]), .rd0(), .wr1());
    tb_mem #(.AW(10), .WAIT(40)) u_r3 (.clk, .rst_n, .rx_vld(s_rx_vld[3]), .rx(s_rx[3]),
                             .tx_vld(s_tx_vld[3]), .tx(s_tx[3]), .rd0, .wr1);
    tb_mem #(.AW(10), .ERR(1)) u_r5 (.clk, .rst_n, .rx_vld(s_rx_vld[5]), .rx(s_rx[5]),
                             .tx_vld(s_tx_vld[5]), .tx(s_tx[5]), .rd0(), .wr1());

    logic [4:1] trig = 0;
    wire  [1:0] irq;
    dma dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .m_req(m_req[0]), .m_idx(m_idx[0]), .m_mem(m_mem[0]), .m_gnt(m_gnt[0]), .m_err(m_err[0]),
        .m_tx_vld(m_tx_vld[0]), .m_tx(m_tx[0]), .m_rx_vld(m_rx_vld[0]), .m_rx(m_rx[0]),
        .trig, .irq
    );

    localparam logic [11:0] SRC = 12'h00, DST = 12'h04, CNT = 12'h08, CTRL = 12'h0C, STAT = 12'h10;
    localparam int EN = 1, SINC = 2, DINC = 4, IE = 64, BYTE = 1 << 7, HALF = 2 << 7;
    localparam logic [31:0] R10 = 32'h4000_A000, M16 = 32'h8000_0000, R3 = 32'h4000_3000;
    localparam logic [31:0] R5 = 32'h4000_5000, R12 = 32'h4000_C000;

    task automatic wr(input int c, input logic [11:0] a, input logic [31:0] d);
        u_drv.wr(24'(a + 12'(c * 32)), d);
    endtask
    task automatic rd(input int c, input logic [11:0] a, output logic [31:0] r);
        u_drv.rd(24'(a + 12'(c * 32)), r);
    endtask

    int errors = 0;
    task automatic check(input string what, input logic [31:0] got, input logic [31:0] exp);
        if (got !== exp) begin
            errors++;
            $display("ERROR %0t: %s = %h, expected %h", $time, what, got, exp);
        end
    endtask

    task automatic setup(input int c, input logic [31:0] s, input logic [31:0] d, input int n,
                         input int ctrl);
        wr(c, SRC, s);
        wr(c, DST, d);
        wr(c, CNT, n);
        wr(c, CTRL, ctrl);
    endtask

    task automatic wait_idle(input int c, output logic [31:0] st);
        do rd(c, STAT, st); while (st[0]);
    endtask

    bit rx_src = 0;
    int rx_left = 0;
    always @(posedge clk) begin
        if (rd0) begin
            trig[1] <= 0;
            if (rx_left > 0) begin
                rx_left--;
                fork begin repeat (30) @(posedge clk); trig[1] <= 1; end join_none
            end
        end
        if (wr1) begin
            trig[2] <= 0;
            fork begin repeat (30) @(posedge clk); trig[2] <= 1; end join_none
        end
    end

    int order[$];
    always @(posedge clk) if (m_gnt[0] && dut.state == dut.WREQ) order.push_back(dut.cur);

    logic [31:0] r, st;
    longint t0;

    initial begin
        repeat (3) @(posedge clk);
        rst_n = 1;
        repeat (3) @(posedge clk);

        for (int c = 0; c < 2; c++) begin
            rd(c, CTRL, r); check("CTRL reset", r, 0);
            rd(c, STAT, r); check("STAT reset", r, 0);
            wr(c, SRC, 32'h1234_5677 + c);
            wr(c, DST, 32'h8765_4320 + c);
            wr(c, CNT, 32'hFFFF_ABCD - c);
            wr(c, CTRL, 32'h1FE);
        end
        for (int c = 0; c < 2; c++) begin
            rd(c, SRC, r); check("SRC", r, 32'h1234_5677 + c);
            rd(c, DST, r); check("DST", r, 32'h8765_4320 + c);
            rd(c, CNT, r); check("COUNT", r, 32'hABCD - c);
            rd(c, CTRL, r); check("CTRL", r, 32'h1FE);
            rd(c, SRC, r); check("SRC again", r, 32'h1234_5677 + c);
            wr(c, CTRL, 0);
        end
        check("irq off", irq, 0);

        for (int i = 0; i < 256; i++) begin
            u_r10.mem[i] = 32'hA5A5_0000 ^ (i * 32'h0101_0103);
            u_m16.mem[i] = 32'hDEAD_BEEF;
        end
        setup(0, R10 + 32'h40, M16 + 32'h80, 16, EN | SINC | DINC | IE);
        t0 = $time;
        wait (irq[0]);
        $display("register -> memory window: %0d words in %0d clks (%.1f clks a word)",
                 16, ($time - t0) / 20, ($time - t0) / 20.0 / 16);
        for (int i = 0; i < 18; i++)
            check($sformatf("copy word %0d", i), u_m16.mem[32 + i - 1],
                  (i == 0 || i == 17) ? 32'hDEAD_BEEF : u_r10.mem[16 + i - 1]);
        rd(0, STAT, r); check("DONE", r, 32'h2);
        rd(0, CTRL, r); check("EN cleared", r, SINC | DINC | IE);
        rd(0, CNT, r);  check("COUNT 0", r, 0);
        rd(0, SRC, r);  check("SRC after", r, R10 + 32'h80);
        rd(0, DST, r);  check("DST after", r, M16 + 32'hC0);
        wr(0, STAT, 2);
        check("irq cleared", irq, 0);

        setup(1, M16 + 32'h84, R10 + 32'h200, 4, EN | DINC);
        wait_idle(1, st);
        check("fixed source DONE", st, 32'h2);
        for (int i = 0; i < 4; i++) check("fixed source", u_r10.mem[128 + i], u_m16.mem[33]);
        rd(1, SRC, r); check("SRC fixed", r, M16 + 32'h84);

        order.delete();
        setup(0, R10, M16 + 32'h300, 8, SINC | DINC);
        setup(1, R10 + 32'h100, M16 + 32'h380, 8, SINC | DINC);
        wr(0, CTRL, EN | SINC | DINC);
        wr(1, CTRL, EN | SINC | DINC);
        wait_idle(0, st);
        wait_idle(1, st);
        for (int i = 0; i < 8; i++) begin
            check("channel 0", u_m16.mem[192 + i], u_r10.mem[i]);
            check("channel 1", u_m16.mem[224 + i], u_r10.mem[64 + i]);
        end
        begin
            int alt = 0;
            for (int i = 1; i < order.size(); i++) if (order[i] != order[i-1]) alt++;
            if (alt < 12) begin
                errors++;
                $display("ERROR: words not interleaved (%0d changes)", alt);
            end
        end

        u_r3.mem[0] = 32'h55;
        rx_left = 5;
        setup(0, R3, M16 + 32'h100, 6, EN | DINC | (1 << 3));
        rd(0, STAT, r); check("waits for its trigger", r, 1);
        rd(0, CNT, r); check("no word yet", r, 6);
        trig[1] <= 1;
        wait_idle(0, st);
        check("receiver DONE", st, 2);
        for (int i = 0; i < 6; i++) check("received", u_m16.mem[64 + i], 32'h55);
        trig[2] <= 1;
        setup(1, M16 + 32'h80, R3 + 4, 5, EN | SINC | (2 << 3));
        wait_idle(1, st);
        check("transmitter DONE", st, 2);
        check("last sent", u_r3.mem[1], u_m16.mem[36]);
        check("transmitter frames", u_r3.frames, 6 + 5);
        trig[2] <= 0;

        setup(0, R10, R12, 4, EN | SINC | DINC | IE);
        wait_idle(0, st);
        check("no target: ERR, ERRW", st, 32'hC);
        check("error irq", irq[0], 1);
        rd(0, CNT, r); check("COUNT kept", r, 4);
        rd(0, CTRL, r); check("EN cleared", r & 1, 0);
        setup(0, R5 + 8, M16, 4, EN | SINC | DINC);
        wait_idle(0, st);
        check("error response: ERR", st, 32'h4);
        rd(0, SRC, r); check("SRC past the failed word", r, R5 + 12);
        setup(0, R10, R5 + 8, 4, EN | SINC | DINC);
        wait_idle(0, st);
        check("write error response: ERR, ERRW", st, 32'hC);
        rd(0, DST, r); check("DST past the failed word", r, R5 + 12);
        rd(0, CNT, r); check("COUNT counts the failed write", r, 3);
        setup(0, 32'h5000_0000, M16, 4, EN | SINC | DINC);
        wait_idle(0, st);
        check("outside the regions: ERR", st, 32'h4);
        setup(0, R10, 32'h4000_D000, 4, EN | SINC | DINC);
        wait_idle(0, st);
        check("own window: ERR, ERRW", st, 32'hC);
        setup(0, 32'hC000_0000, M16, 4, EN | SINC | DINC);
        wait_idle(0, st);
        check("core-local: ERR", st, 32'h4);
        wr(0, STAT, 32'h6);
        rd(0, STAT, r); check("ERR cleared", r, 0);
        wr(0, CTRL, 0);

        setup(1, R10, M16, 0, EN);
        wait_idle(1, st);
        check("COUNT 0: DONE", st, 2);

        for (int i = 0; i < 16; i++) u_r3.mem[i] = 32'h3000 + i;
        setup(1, R3, M16 + 32'h280, 16, EN | SINC | DINC);
        begin
            logic [31:0] prev = 17;
            for (int k = 0; k < 6; k++) begin
                rd(1, CNT, r);
                if (r > prev || r > 16) begin
                    errors++;
                    $display("ERROR: COUNT while busy %0d after %0d", r, prev);
                end
                prev = r;
                rd(1, SRC, r);
                if (r != R3 + 4 * (16 - prev) && r != R3 + 4 * (17 - prev)) begin
                    errors++;
                    $display("ERROR: SRC while busy %h, COUNT %0d", r, prev);
                end
            end
            wr(1, SRC, 32'h4000_A000);
            wr(1, CTRL, SINC | DINC);
            wait_idle(1, st);
            rd(1, CNT, r);
            $display("stopped with COUNT %0d", r);
            if (r == 0 || r >= prev) begin
                errors++;
                $display("ERROR: stop: COUNT %0d, before %0d", r, prev);
            end
            for (int i = 0; i < 16 - r; i++) check("copied before the stop", u_m16.mem[160 + i], 32'h3000 + i);
            rd(1, SRC, st); check("SRC write ignored", st, R3 + 4 * (16 - r));
        end

        for (int so = 0; so < 4; so++)
            for (int dof = 0; dof < 4; dof++) begin
                logic [31:0] sa, da;
                int n;
                sa = R10 + 32'h200 + 32'(so);
                da = M16 + 32'h300 + 32'(dof);
                n  = 9 + so;
                for (int i = 0; i < 256; i++) u_r10.mem[i] = 32'h0302_0100 + i * 32'h0404_0404;
                for (int i = 191; i < 201; i++) u_m16.mem[i] = 32'hEEEE_EEEE;
                u_r10.acc.delete();
                u_m16.acc.delete();
                setup(0, sa, da, n, EN | SINC | DINC | BYTE);
                wait_idle(0, st);
                check($sformatf("byte copy %0d->%0d DONE", so, dof), st, 2);
                for (int i = -1; i <= n; i++) begin
                    int sb, db;
                    logic [7:0] got, exp;
                    sb  = 32'h200 + so + i;
                    db  = 32'h300 + dof + i;
                    got = u_m16.mem[db >> 2][8 * (db & 3) +: 8];
                    exp = (i < 0 || i == n) ? 8'hEE : u_r10.mem[sb >> 2][8 * (sb & 3) +: 8];
                    check($sformatf("byte copy %0d->%0d byte %0d", so, dof, i), 32'(got), 32'(exp));
                end
                for (int i = 0; i < n; i++) begin
                    check("byte read sel", 32'(u_r10.acc[i]), 32'(1 << ((so + i) & 3)));
                    check("byte write sel", 32'(u_m16.acc[i]), 32'h10 | 32'(1 << ((dof + i) & 3)));
                end
                rd(0, SRC, r); check("byte SRC after", r, sa + 32'(n));
                rd(0, DST, r); check("byte DST after", r, da + 32'(n));
            end

        for (int so = 0; so < 4; so += 2)
            for (int dof = 0; dof < 4; dof += 2) begin
                logic [31:0] sa, da;
                sa = M16 + 32'h20 + 32'(so);
                da = R10 + 32'h2C0 + 32'(dof);
                for (int i = 0; i < 32; i++) u_m16.mem[8 + i] = 32'hB0B1_0000 + i * 32'h0001_0101;
                for (int i = 175; i < 182; i++) u_r10.mem[i] = 32'h7777_7777;
                u_m16.acc.delete();
                u_r10.acc.delete();
                setup(1, sa, da, 7, EN | SINC | DINC | HALF);
                wait_idle(1, st);
                check("half copy DONE", st, 2);
                for (int i = -1; i <= 7; i++) begin
                    int sb, db;
                    logic [15:0] got, exp;
                    sb  = 32'h20 + so + 2 * i;
                    db  = 32'h2C0 + dof + 2 * i;
                    got = u_r10.mem[db >> 2][8 * (db & 3) +: 16];
                    exp = (i < 0 || i == 7) ? 16'h7777 : u_m16.mem[sb >> 2][8 * (sb & 3) +: 16];
                    check($sformatf("half copy %0d->%0d half %0d", so, dof, i), 32'(got), 32'(exp));
                end
                for (int i = 0; i < 7; i++) begin
                    check("half read sel", 32'(u_m16.acc[i]), ((so + 2 * i) & 2) ? 32'hC : 32'h3);
                    check("half write sel", 32'(u_r10.acc[i]), ((dof + 2 * i) & 2) ? 32'h1C : 32'h13);
                end
                rd(1, SRC, r); check("half SRC after", r, sa + 14);
                rd(1, DST, r); check("half DST after", r, da + 14);
            end

        for (int i = 0; i < 4; i++) u_m16.mem[100 + i] = 32'h4443_4241 + i * 32'h0404_0404;
        u_r3.wlog.delete();
        trig[2] <= 1;
        setup(0, M16 + 32'h191, R3 + 4, 10, EN | SINC | (2 << 3) | BYTE);
        wait_idle(0, st);
        check("byte transmitter DONE", st, 2);
        check("byte transmitter writes", u_r3.wlog.size(), 10);
        for (int i = 0; i < u_r3.wlog.size() && i < 10; i++) begin
            logic [35:0] e;
            e = u_r3.wlog[i];
            check("byte transmitter sel", 32'(e[35:32]), 1);
            check("byte transmitter data", 32'(e[7:0]), 32'h42 + i);
        end
        trig[2] <= 0;
        for (int i = 0; i < 4; i++) u_m16.mem[110 + i] = 32'hCCCC_CCCC;
        u_r3.mem[0] = 32'hFFFF_FF5A;
        rx_left = 5;
        setup(1, R3, M16 + 32'h1B9, 6, EN | DINC | (1 << 3) | BYTE);
        trig[1] <= 1;
        wait_idle(1, st);
        check("byte receiver DONE", st, 2);
        check("byte receiver", u_m16.mem[110], 32'h5A5A_5ACC);
        check("byte receiver", u_m16.mem[111], 32'hCC5A_5A5A);
        check("byte receiver", u_m16.mem[112], 32'hCCCC_CCCC);

        u_r10.acc.delete();
        u_m16.acc.delete();
        setup(0, R10 + 1, M16, 4, EN | SINC | DINC | HALF | IE);
        wait_idle(0, st);
        check("half SRC odd: ERR, ALGN", st, 32'h14);
        check("misaligned irq", irq[0], 1);
        setup(0, R10 + 2, M16, 4, EN | SINC | DINC);
        wait_idle(0, st);
        check("word SRC +2: ERR, ALGN", st, 32'h14);
        setup(0, R10, M16 + 3, 4, EN | SINC | DINC | HALF);
        wait_idle(0, st);
        check("half DST odd: ERR, ERRW, ALGN", st, 32'h1C);
        setup(0, R10 + 4, M16 + 1, 4, EN | SINC | DINC);
        wait_idle(0, st);
        check("word DST +1: ERR, ERRW, ALGN", st, 32'h1C);
        check("misaligned: no frames", u_r10.acc.size() + u_m16.acc.size(), 0);
        rd(0, CNT, r); check("misaligned: COUNT kept", r, 4);
        rd(0, SRC, r); check("misaligned: SRC kept", r, R10 + 4);
        setup(0, 32'h5000_0001, M16, 4, EN | SINC | DINC | BYTE);
        wait_idle(0, st);
        check("byte outside the regions: ERR, no ALGN", st, 32'h4);
        setup(0, R10 + 2, M16, 4, EN | SINC | DINC);
        wait_idle(0, st);
        wr(0, STAT, 32'h4);
        rd(0, STAT, r); check("ERR cleared with ALGN", r, 0);
        wr(0, CTRL, 0);

        for (int i = 0; i < 256; i++) u_r10.mem[i] = 32'h1111_1111 * (i & 15) ^ (i << 8);
        for (int i = 0; i < 64; i++) u_m16.mem[i] = 32'hDEAD_BEEF;
        order.delete();
        setup(0, R10 + 32'h103, M16 + 32'h1, 24, SINC | DINC | BYTE);
        setup(1, R10 + 32'h200, M16 + 32'h80, 12, SINC | DINC);
        wr(0, CTRL, EN | SINC | DINC | BYTE);
        wr(1, CTRL, EN | SINC | DINC);
        wait_idle(0, st);
        check("mixed bytes DONE", st, 2);
        wait_idle(1, st);
        check("mixed words DONE", st, 2);
        for (int i = 0; i < 24; i++) begin
            int sb, db;
            sb = 32'h103 + i;
            db = 1 + i;
            check("mixed bytes", 32'(u_m16.mem[db >> 2][8 * (db & 3) +: 8]),
                  32'(u_r10.mem[sb >> 2][8 * (sb & 3) +: 8]));
        end
        check("mixed bytes: byte 0 kept", 32'(u_m16.mem[0][7:0]), 32'hEF);
        check("mixed bytes: byte 25 kept", 32'(u_m16.mem[6][15:8]), 32'hBE);
        for (int i = 0; i < 12; i++) check("mixed words", u_m16.mem[32 + i], u_r10.mem[128 + i]);
        begin
            int alt = 0;
            for (int i = 1; i < order.size(); i++) if (order[i] != order[i-1]) alt++;
            if (alt < 20) begin
                errors++;
                $display("ERROR: mixed sizes not interleaved (%0d changes)", alt);
            end
        end

        setup(0, R10, M16, 16, EN | SINC | DINC | BYTE | IE);
        t0 = $time;
        wait (irq[0]);
        $display("register -> memory window: %0d bytes in %0d clks (%.1f clks a byte)",
                 16, ($time - t0) / 20, ($time - t0) / 20.0 / 16);
        wr(0, STAT, 2);
        wr(0, CTRL, 0);

        if (errors == 0) $display("PASS");
        else $display("FAIL: %0d errors", errors);
        $finish;
    end

    initial begin
        #20ms;
        $display("FAIL: timeout");
        $finish;
    end
endmodule

`default_nettype wire

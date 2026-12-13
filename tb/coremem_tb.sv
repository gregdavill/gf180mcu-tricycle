`timescale 1ns / 1ps
`default_nettype none

module coremem_tb;
    localparam int N = 3;

    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv #(.AW(10)) u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    logic [N-1:0] core_held = '1;
    logic         hold = 1'b0;
    wire  [N-1:0] cm_sel;
    wire          cm_we;
    wire  [  8:0] cm_adr;
    wire  [  7:0] cm_wdat;
    logic [  7:0] cm_rdat[N];

    coremem #(.NUM_CORES(N), .MEMSIZE(512)) dut (
        .clk_i(clk), .rst_n, .rx_vld, .rx, .tx_vld, .tx,
        .core_held, .hold,
        .cm_sel, .cm_we, .cm_adr, .cm_wdat, .cm_rdat
    );

    logic [8:0] dbg_adr = 9'h0;
    wire  [N-1:0] p_sel = hold ? '1 : cm_sel;
    wire          p_we  = hold ? 1'b0 : cm_we;
    wire  [  8:0] p_adr = hold ? dbg_adr : cm_adr;

    logic [7:0] mem[N][512];
    for (genvar k = 0; k < N; k++) begin : g_core
        always @(posedge clk) begin
            if (p_sel[k] && p_we) mem[k][p_adr] <= cm_wdat;
            if (p_sel[k]) cm_rdat[k] <= #2 mem[k][p_adr];
        end
    end

    int errors = 0;
    task automatic check(input string what, input logic [31:0] got, input logic [31:0] exp);
        if (got !== exp) begin
            errors++;
            $display("FAIL %s: got %08x expected %08x", what, got, exp);
        end
    endtask

    int cnt_busy = 0;
    always @(posedge clk) begin
        if (dut.busy && !hold) cnt_busy <= cnt_busy + 1;
    end

    int hold_mode = 0, hold_at = 0, hold_len = 1, hold_pct = 30;
    int since_busy = 0;
    always @(negedge clk) begin
        since_busy <= dut.busy ? since_busy + 1 : 0;
        case (hold_mode)
            1: hold <= dut.busy && since_busy >= hold_at && since_busy < hold_at + hold_len;
            2: hold <= dut.busy && ($urandom_range(99) < hold_pct);
            default: hold <= 1'b0;
        endcase
        dbg_adr <= 9'($urandom);
    end

    function automatic logic [31:0] word(int core, int a);
        return {mem[core][a+3], mem[core][a+2], mem[core][a+1], mem[core][a]};
    endfunction

    task automatic cm_wr(input int core, input int off, input logic [3:0] s, input logic [31:0] d);
        u_drv.wr(24'(core * 512 + off), d, s);
    endtask
    task automatic cm_rd(input int core, input int off, output logic [31:0] r);
        u_drv.rd(24'(core * 512 + off), r);
    endtask

    logic [31:0] r, exp, d;
    logic [3:0] sl;
    int core, off;
    int c0;

    initial begin
        for (int k = 0; k < N; k++)
            for (int i = 0; i < 512; i++) mem[k][i] = 8'($urandom);
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (4) @(negedge clk);

        c0 = cnt_busy;
        cm_wr(1, 12'h010, 4'hf, 32'h4433_2211);
        check("write busy cycles", 32'(cnt_busy - c0), 4);
        check("write data", word(1, 'h10), 32'h4433_2211);
        c0 = cnt_busy;
        cm_rd(1, 12'h010, r);
        check("read busy cycles", 32'(cnt_busy - c0), 5);
        check("word read", r, 32'h4433_2211);

        for (core = 0; core < N; core++) begin
            for (off = 0; off < 512; off += 4) begin
                d = $urandom;
                exp = word(core, off);
                for (int b = 0; b < 4; b++) begin
                    sl[b] = (off / 4 + b) % 3 != 0;
                    if (sl[b]) exp[b*8+:8] = d[b*8+:8];
                end
                cm_wr(core, off, sl, d);
                check($sformatf("write core %0d off %0d", core, off), word(core, off), exp);
                c0 = cnt_busy;
                cm_rd(core, off, r);
                check($sformatf("read core %0d off %0d", core, off), r, exp);
                check("read cycles", 32'(cnt_busy - c0), 5);
            end
        end
        for (off = 0; off < 16; off++) begin
            for (int s = 1; s < 16; s++) begin
                u_drv.access(1'b0, 24'(2 * 512 + off), 4'(s), 32'd0, r);
                check($sformatf("sel read off %0d sel %0x", off, s), r, word(2, off & ~3));
            end
        end
        for (off = 0; off < 8; off++) begin
            exp = word(0, off & ~3);
            exp[(off & 3)*8+:8] = 8'hA5;
            u_drv.access(1'b1, 24'(off), 4'(1 << (off & 3)), 32'hA5A5_A5A5, r);
            check($sformatf("byte write off %0d", off), word(0, off & ~3), exp);
        end

        core_held = 3'b101;
        d = word(1, 0);
        cm_rd(1, 0, r);
        check("not held read", r, 0);
        cm_wr(1, 0, 4'hf, 32'hDEAD_BEEF);
        check("not held write", word(1, 0), d);
        core_held = '1;
        u_drv.access(1'b0, 24'(3 * 512), 4'hf, 32'd0, r);
        check("nonexistent read", r, 0);
        u_drv.access(1'b0, 24'(7 * 512 + 8), 4'hf, 32'd0, r);
        check("nonexistent read 7", r, 0);

        for (int len = 1; len <= 3; len++) begin
            for (int at = 0; at < 8; at++) begin
                hold_mode = 1; hold_at = at; hold_len = len;
                for (core = 0; core < N; core++) begin
                    exp = word(core, 'h24);
                    cm_rd(core, 'h24, r);
                    check($sformatf("hold read at %0d len %0d core %0d", at, len, core), r, exp);
                end
            end
        end
        for (int len = 1; len <= 3; len++) begin
            for (int at = 0; at < 6; at++) begin
                hold_mode = 1; hold_at = at; hold_len = len;
                d = $urandom;
                exp = word(1, 'h40);
                exp[31:24] = d[31:24];
                exp[15:0] = d[15:0];
                cm_wr(1, 'h40, 4'b1011, d);
                check($sformatf("hold write at %0d len %0d", at, len), word(1, 'h40), exp);
            end
        end
        hold_mode = 2;
        for (int pct = 10; pct <= 90; pct += 40) begin
            hold_pct = pct;
            for (int i = 0; i < 300; i++) begin
                core = $urandom_range(N - 1);
                off = 4 * $urandom_range(127);
                if (i % 4 == 0) begin
                    cm_wr(core, off, 4'hf, $urandom);
                end
                exp = word(core, off);
                cm_rd(core, off, r);
                check($sformatf("random hold %0d%% core %0d off %0d", pct, core, off), r, exp);
            end
        end
        hold_mode = 0;

        repeat (4) @(negedge clk);
        if (errors == 0) $display("PASS");
        else $display("FAIL: %0d errors", errors);
        $finish;
    end

    initial begin
        #50ms;
        $display("FAIL: timeout");
        $finish;
    end
endmodule

`default_nettype wire

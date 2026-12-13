`timescale 1ns / 1ps
`default_nettype none

module i2c_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    wire scl_oe, sda_oe, irq, busy;
    logic scl_q, sda_q;

    i2c dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .scl_oe, .sda_oe, .scl_i(scl_q), .sda_i(sda_q), .irq, .busy
    );

    logic m_scl, m_sda;
    always_ff @(posedge clk) begin
        m_scl <= scl_oe;
        m_sda <= sda_oe;
    end
    logic s_scl = 0, s_sda = 0, rogue = 0;
    logic r_scl = 0;
    wire #(150, 5) scl = !(m_scl || s_scl || r_scl);
    wire #(150, 5) sda = !(m_sda || s_sda || rogue);
    always_ff @(posedge clk) begin
        scl_q <= scl;
        sda_q <= sda;
    end

    int starts = 0, stops = 0;

    localparam logic [6:0] SADDR = 7'h50;
    int          stretch = 400;
    logic [7:0]  mem [256];
    logic [7:0]  ptr = 0;
    logic [7:0]  sh;
    int          bitn;
    logic        rw, first;
    typedef enum {S_IDLE, S_ADDR, S_ACK_A, S_WR, S_ACK_W, S_TX, S_MACK} sst_t;
    sst_t        st = S_IDLE;

    always @(negedge sda) if (scl) begin
        starts++;
        st = S_ADDR;
        bitn = 0;
        s_sda <= #30 0;
    end
    always @(posedge sda) if (scl) begin
        stops++;
        st = S_IDLE;
        s_sda <= #30 0;
    end
    always @(posedge scl) begin
        case (st)
            S_ADDR, S_WR: begin
                sh = {sh[6:0], sda};
                bitn++;
            end
            S_MACK: rw = sda;
            default: ;
        endcase
    end

    task automatic do_stretch();
        s_scl = 1;
        #(stretch);
        s_scl = 0;
    endtask

    always @(negedge scl) begin
        case (st)
            S_ADDR: if (bitn == 8) begin
                if (sh[7:1] == SADDR) begin
                    rw = sh[0];
                    s_sda <= #30 1;
                    st = S_ACK_A;
                end else st = S_IDLE;
            end
            S_ACK_A: begin
                bitn = 0;
                if (rw) begin
                    sh = mem[ptr];
                    ptr++;
                    s_sda <= #30 !sh[7];
                    st = S_TX;
                end else begin
                    s_sda <= #30 0;
                    first = 1;
                    st = S_WR;
                end
                do_stretch();
            end
            S_WR: if (bitn == 8) begin
                s_sda <= #30 1;
                st = S_ACK_W;
            end
            S_ACK_W: begin
                s_sda <= #30 0;
                if (first) ptr = sh;
                else begin
                    mem[ptr] = sh;
                    ptr++;
                end
                first = 0;
                bitn = 0;
                st = S_WR;
                do_stretch();
            end
            S_TX: begin
                bitn++;
                if (bitn == 8) begin
                    s_sda <= #30 0;
                    st = S_MACK;
                end else begin
                    sh = {sh[6:0], 1'b0};
                    s_sda <= #30 !sh[7];
                end
            end
            S_MACK: begin
                if (!rw) begin
                    sh = mem[ptr];
                    ptr++;
                    bitn = 0;
                    s_sda <= #30 !sh[7];
                    st = S_TX;
                    do_stretch();
                end else st = S_IDLE;
            end
            default: ;
        endcase
    end

    localparam logic [11:0] CMD = 12'h0, STAT = 12'h4, CTRL = 12'h8, DIV = 12'hC;
    localparam int START = 1 << 8, WRITE = 1 << 9, READ = 1 << 10, STOP = 1 << 11, NACK = 1 << 12;

    task automatic wr(input logic [11:0] a, input logic [31:0] d);
        u_drv.wr(24'(a), d);
    endtask

    task automatic rd(input logic [11:0] a, output logic [31:0] r);
        u_drv.rd(24'(a), r);
    endtask

    int errors = 0;
    task automatic check(input string what, input logic [31:0] got, input logic [31:0] exp);
        if (got !== exp) begin
            errors++;
            $display("ERROR %0t: %s = %h, expected %h", $time, what, got, exp);
        end
    endtask

    task automatic cmd(input int c, output logic [31:0] stat);
        wr(CMD, 32'(c));
        while (busy) @(posedge clk);
        @(posedge clk);
        rd(STAT, stat);
    endtask

    realtime t_rise, t_fall;
    realtime hi_min = 1e9, lo_min = 1e9, per_last;
    always @(posedge scl) begin
        t_rise = $realtime;
        if (t_fall > 0 && t_rise - t_fall < lo_min) lo_min = t_rise - t_fall;
        if (t_rise > 0) per_last = t_rise;
    end
    always @(negedge scl) begin
        if (t_rise > 0 && $realtime - t_rise < hi_min) hi_min = $realtime - t_rise;
        t_fall = $realtime;
    end

    logic [31:0] r;

    initial begin
        for (int i = 0; i < 256; i++) mem[i] = 8'(i ^ 8'hFF);
        repeat (3) @(posedge clk);
        rst_n = 1;
        repeat (3) @(posedge clk);

        rd(DIV, r);  check("DIV reset", r, 32'h7C);
        rd(CTRL, r); check("CTRL reset", r, 32'hA000);
        rd(STAT, r); check("STAT reset", r, 32'h0);
        check("lines released", {scl_oe, sda_oe}, 2'b00);
        starts = 0;
        stops = 0;

        cmd(START | WRITE | 8'hA0, r);
        check("address ACK", r, 32'h58);
        begin
            realtime t0;
            fork
                cmd(WRITE | 8'h10, r);
                begin
                    @(posedge scl) t0 = $realtime;
                    @(posedge scl);
                    if ($realtime - t0 < 9900 || $realtime - t0 > 10400) begin
                        errors++;
                        $display("ERROR: SCL period at 100 kHz %f ns", $realtime - t0);
                    end
                end
            join
        end
        check("pointer ACK", r & 32'h3, 0);
        cmd(WRITE | STOP | 8'h5A, r);
        check("data ACK, STOP", r, 32'h08);
        check("mem[0x10]", mem[16], 8'h5A);

        wr(DIV, 32'd9);
        hi_min = 1e9;
        lo_min = 1e9;
        cmd(START | WRITE | 8'hA0, r);
        cmd(WRITE | 8'h20, r);
        cmd(WRITE | 8'h11, r);
        cmd(WRITE | 8'h22, r);
        cmd(WRITE | STOP | 8'h33, r);
        check("write, STOP", r, 32'h08);
        check("mem[0x20]", mem[32], 8'h11);
        check("mem[0x21]", mem[33], 8'h22);
        check("mem[0x22]", mem[34], 8'h33);
        if (hi_min < 2 * 200 - 1) begin
            errors++;
            $display("ERROR: SCL high %f ns", hi_min);
        end
        if (lo_min < 2 * 200 - 1) begin
            errors++;
            $display("ERROR: SCL low %f ns", lo_min);
        end

        cmd(START | WRITE | 8'hA0, r);
        cmd(WRITE | 8'h20, r);
        cmd(START | WRITE | 8'hA1, r);
        check("read address ACK", r & 32'h3, 0);
        cmd(READ, r);
        rd(CMD, r); check("read 0", r, 32'h11);
        cmd(READ, r);
        rd(CMD, r); check("read 1", r, 32'h22);
        cmd(READ | NACK | STOP, r);
        check("read, STOP", r, 32'h08);
        rd(CMD, r); check("read 2", r, 32'h33);
        check("slave saw NACK", rw, 1);
        cmd(START | WRITE | 8'hA0, r);
        cmd(WRITE | 8'h80, r);
        cmd(START | WRITE | 8'hA1, r);
        for (int k = 0; k < 4; k++) begin
            cmd(READ | (k == 3 ? NACK | STOP : 0), r);
            rd(CMD, r); check("sequential read", r, 32'(8'(8'h80 + k) ^ 8'hFF));
        end

        cmd(START | WRITE | 8'hB0, r);
        check("NACK", r, 32'h5A);
        cmd(STOP, r);
        check("STOP", r, 32'h0A);
        check("lines released", {m_scl, m_sda}, 2'b00);

        stretch = 5000;
        cmd(START | WRITE | 8'hA0, r);
        cmd(WRITE | 8'h40, r);
        cmd(WRITE | STOP | 8'hE7, r);
        check("stretched write", mem[64], 8'hE7);
        stretch = 400;

        wr(DIV, 32'h1E);
        begin
            realtime t0;
            fork
                cmd(START | WRITE | STOP | 8'hA0, r);
                begin
                    @(posedge scl) t0 = $realtime;
                    @(posedge scl);
                    if ($realtime - t0 < 2480 || $realtime - t0 > 2800) begin
                        errors++;
                        $display("ERROR: SCL period at 400 kHz %f ns", $realtime - t0);
                    end
                end
            join
        end
        wr(DIV, 32'd9);

        fork
            cmd(START | WRITE | 8'hFF, r);
            begin
                @(negedge scl);
                @(negedge scl);
                rogue = 1;
            end
        join
        check("arbitration lost", r, 32'h4C);
        check("released after AL", {scl_oe, sda_oe}, 2'b00);
        rogue = 0;
        wr(STAT, 32'h4);
        rd(STAT, r); check("AL cleared", r, 32'h08);
        repeat (50) @(posedge clk);

        wr(STAT, 32'h8);
        wr(CTRL, 32'h1);
        check("no irq", irq, 0);
        wr(CMD, START | WRITE | 8'hA0);
        wr(CMD, STOP);
        while (busy) @(posedge clk);
        @(posedge clk);
        check("irq", irq, 1);
        rd(STAT, r); check("second CMD dropped (still held)", r, 32'h58);
        cmd(STOP, r);
        wr(STAT, 32'h8);
        check("irq cleared", irq, 0);
        check("STARTs", starts, 11);
        check("STOPs (two repeated STARTs)", stops, 9);

        wr(CTRL, 32'h0000_A000);
        fork
            begin
                rogue = 1;
                #1000 r_scl = 1;
                repeat (6) begin
                    #1000 r_scl = 0;
                    #1000 r_scl = 1;
                end
                #1000 r_scl = 0;
                #1000 rogue = 0;
            end
            begin
                #500;
                rd(STAT, r); check("BBUSY from the other master", r, 32'h40);
                wr(CMD, START | WRITE | 8'hA0);
                repeat (20) @(posedge clk);
                rd(STAT, r); check("START waits: BUSY, BBUSY", r, 32'h41);
                check("waiting: lines released", {scl_oe, sda_oe}, 2'b00);
            end
        join
        begin
            realtime t_stop, t_start;
            @(posedge sda) t_stop = $realtime;
            @(negedge sda) t_start = $realtime;
            if (t_start - t_stop < 4 * 200) begin
                errors++;
                $display("ERROR: bus free time %f ns before our START", t_start - t_stop);
            end
            $display("bus free before the START: %0.0f ns", t_start - t_stop);
        end
        while (busy) @(posedge clk);
        @(posedge clk);
        rd(STAT, r); check("START after the STOP: ACK, HELD, BBUSY", r, 32'h58);
        cmd(START | WRITE | 8'hA0, r);
        check("repeated START", r, 32'h58);
        cmd(STOP, r);
        check("STOP clears BBUSY", r, 32'h08);

        rogue = 1;
        #1000 r_scl = 1;
        #1000 rogue = 0;
        #1000 r_scl = 0;
        #1000;
        rd(STAT, r); check("left busy", r, 32'h48);
        wr(STAT, 32'h40);
        rd(STAT, r); check("BBUSY cleared", r, 32'h08);

        rogue = 1;
        #1000 r_scl = 1;
        #1000 rogue = 0;
        #1000 r_scl = 0;
        wr(CTRL, 32'h0000_0100);
        begin
            realtime t0;
            t0 = $realtime;
            cmd(START | WRITE | 8'hA0, r);
            check("left busy: freed after TOUT, ACK", r, 32'h58);
            if ($realtime - t0 < 12800) begin
                errors++;
                $display("ERROR: freed after %f ns, TOUT 12.8 us", $realtime - t0);
            end
        end
        cmd(STOP, r);

        fork
            cmd(START | WRITE | 8'hA0, r);
            begin
                repeat (9) @(negedge scl);
                r_scl = 1;
            end
        join
        check("stretch timeout: TO, DONE, BBUSY", r, 32'h68);
        check("timeout: lines released", {scl_oe, sda_oe}, 2'b00);
        wr(STAT, 32'h20);
        rd(STAT, r); check("TO cleared", r, 32'h48);

        wr(STAT, 32'h40);
        begin
            int n0;
            n0 = starts;
            cmd(START | WRITE | 8'hA0, r);
            check("stuck SCL: TO, DONE", r, 32'h28);
            check("stuck SCL: no START", starts, n0);
        end
        wr(STAT, 32'h28);
        r_scl = 0;
        #1000;

        check("slave holds SDA", {scl, sda}, 2'b10);
        s_sda = 0;
        st = S_IDLE;
        #1000;

        wr(CTRL, 32'h0);
        stretch = 40000;
        cmd(START | WRITE | 8'hA0, r);
        cmd(WRITE | STOP | 8'h50, r);
        check("TOUT 0: long stretch", r, 32'h08);
        stretch = 400;
        cmd(START | WRITE | 8'hA0, r);
        cmd(WRITE | 8'h50, r);
        cmd(WRITE | STOP | 8'h9C, r);
        check("after the timeouts: write", r, 32'h08);
        check("mem[0x50]", mem[8'h50], 8'h9C);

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

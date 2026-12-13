`timescale 1ns / 1ps
`default_nettype none

module spi_tb;
    logic clk = 0, rst_n = 0;
    always #10 clk = ~clk;

    wire rx_vld, rx, tx_vld, tx;
    sbus_drv u_drv (.clk, .rx_vld, .rx, .tx_vld, .tx);

    wire sck, mosi, cs_n, irq, busy;
    logic miso_pin = 1'b0;
    logic miso_q;

    spi dut (
        .clk_i(clk), .rst_n,
        .rx_vld, .rx, .tx_vld, .tx,
        .sck, .mosi, .cs_n, .miso(miso_q), .irq, .busy
    );

    localparam real TOUT = 6.0;
    localparam real TIN  = 3.0;
    localparam real TV   = 8.0;
    logic sck_q, mosi_q, cs_q;
    always_ff @(posedge clk) begin
        sck_q  <= sck;
        mosi_q <= mosi;
        cs_q   <= cs_n;
    end
    wire #(TOUT) sck_p = sck_q;
    wire #(TOUT) mosi_p = mosi_q;
    wire #(TOUT) cs_p = cs_q;
    wire #(TIN) miso_in = miso_pin;
    always_ff @(posedge clk) miso_q <= miso_in;

    logic       s_cpol = 0, s_cpha = 0;
    logic [7:0] s_tx = 8'h00, s_rx;
    logic [7:0] s_sh;
    int         s_bits;
    int         s_edges;

    always @(negedge cs_p) begin
        s_sh   = s_tx;
        s_bits = 0;
        s_edges = 0;
        if (!s_cpha) miso_pin <= #(TV) s_sh[7];
    end
    always @(sck_p) begin
        if (!cs_p && $time > 0) begin
            logic leading;
            leading = (sck_p != s_cpol);
            s_edges++;
            if (leading == !s_cpha) begin
                s_rx = {s_rx[6:0], mosi_p};
                s_bits++;
            end else begin
                if (s_cpha) miso_pin <= #(TV) s_sh[7];
                else begin
                    s_sh = {s_sh[6:0], 1'b0};
                    miso_pin <= #(TV) s_sh[7];
                end
                if (s_cpha) s_sh = {s_sh[6:0], 1'b0};
            end
        end
    end

    localparam logic [11:0] DATA = 12'h0, STAT = 12'h4, CTRL = 12'h8, DIV = 12'hC;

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

    realtime t_edge[$];
    always @(sck_p) if (!cs_p) t_edge.push_back($realtime);

    logic [31:0] r;

    initial begin
        repeat (3) @(posedge clk);
        rst_n = 1;
        repeat (3) @(posedge clk);

        rd(DIV, r);  check("DIV reset", r, 32'h18);
        rd(CTRL, r); check("CTRL reset", r, 32'h0);
        rd(STAT, r); check("STAT reset", r, 32'h0);
        check("CS# idle", cs_n, 1);
        check("SCK idle", sck, 0);
        wr(CTRL, 32'h1F);
        rd(CTRL, r); check("CTRL", r, 32'h1F);
        wr(CTRL, 32'h0);

        for (int dv = 0; dv < 3; dv++) begin
            int div;
            div = (dv == 2) ? 4 : dv;
            wr(DIV, 32'(div));
            for (int m = 0; m < 4; m++) begin
                logic [7:0] mt, st;
                s_cpol = m[1];
                s_cpha = m[0];
                wr(CTRL, 32'(m[1] | m[0] << 1 | 1 << 3));
                repeat (2) @(posedge clk);
                check($sformatf("SCK idle, mode %0d", m), sck, m[1]);
                for (int k = 0; k < 3; k++) begin
                    mt = 8'h5A ^ 8'(k * 8'h37 + m * 8'h11 + div);
                    st = 8'hC3 ^ 8'(k * 8'h29 + m * 8'h05 + div);
                    s_tx = st;
                    t_edge.delete();
                    wr(DATA, 32'(mt));
                    if (div == 4) begin rd(STAT, r); check("BUSY", r[0], 1); end
                    wait (!busy);
                    repeat (4) @(posedge clk);
                    check($sformatf("CS# after, mode %0d", m), cs_p, 1);
                    rd(DATA, r);
                    check($sformatf("master RX, mode %0d div %0d", m, div), r, 32'(st));
                    check($sformatf("slave RX, mode %0d div %0d", m, div), 32'(s_rx), 32'(mt));
                    check($sformatf("slave bits, mode %0d", m), s_bits, 8);
                    check($sformatf("SCK edges, mode %0d", m), t_edge.size(), 16);
                    if (t_edge.size() == 16) begin
                        real per;
                        per = (t_edge[15] - t_edge[1]) / 7.0;
                        if (per < 20.0 * 2 * (div + 1) - 0.1 || per > 20.0 * 2 * (div + 1) + 0.1) begin
                            errors++;
                            $display("ERROR: SCK period %f ns, div %0d", per, div);
                        end
                    end
                    rd(STAT, r); check("DONE", r[1:0], 2'b10);
                end
            end
        end

        wr(DIV, 32'h1);
        s_cpol = 0;
        s_cpha = 0;
        s_tx = 8'h96;
        wr(CTRL, 32'h4);
        repeat (3) @(posedge clk);
        check("software CS#", cs_n, 0);
        wr(DATA, 32'hA5);
        wait (!busy);
        check("CS# held", cs_n, 0);
        rd(DATA, r); check("software CS RX", r, 32'h96);
        wr(CTRL, 32'h0);
        check("CS# released", cs_n, 1);

        wr(DIV, 32'h10);
        wr(STAT, 32'h2);
        wr(CTRL, 32'h18);
        check("no irq", irq, 0);
        s_tx = 8'h3C;
        wr(DATA, 32'h11);
        wr(DATA, 32'h22);
        wait (!busy);
        @(posedge clk);
        check("first byte kept", 32'(s_rx), 32'h11);
        check("irq", irq, 1);
        repeat (40) @(posedge clk);
        check("no second transfer", busy, 0);
        wr(STAT, 32'h2);
        check("irq cleared", irq, 0);
        rd(STAT, r); check("DONE cleared", r, 32'h0);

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

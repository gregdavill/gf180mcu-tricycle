module mem_periph #(
    parameter int SEED = 1,
    parameter int DW = 32,
    parameter int AW = 10
) (
    input logic clk,
    rst_n,
    stb,
    we,
    input logic [3:0] sel,
    input logic [AW+1:0] adr,
    input logic [DW-1:0] wdat,
    output logic [DW-1:0] rdat,
    output logic ack,
    output int adr_errs
);
    logic [DW-1:0] mem[1024];
    logic [3:0] wait_n;
    integer k;
    initial for (k = 0; k < 1024; k++) mem[k] = DW'(k * 32'h9e3779b1 ^ SEED);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ack <= 0;
            wait_n <= 0;
            adr_errs <= 0;
        end else begin
            ack <= 0;
            if (stb && !ack && AW > 10 && 24'(adr) >> 12 != upper(adr[11:2]))
                adr_errs <= adr_errs + 1;
            if (stb && !ack) begin
                if (wait_n == 0) begin
                    ack <= 1;
                    rdat <= mem[adr[11:2]];
                    if (we)
                        for (int b = 0; b < DW / 8; b++)
                        if (sel[b]) mem[adr[11:2]][b*8+:8] <= wdat[b*8+:8];
                    wait_n <= 4'($urandom % 6);
                end else wait_n <= wait_n - 1;
            end
        end
endmodule

function automatic logic [11:0] upper(input logic [9:0] k);
    return {k, 2'b00} ^ 12'h5a5;
endfunction

module sbus_tb;
    localparam int NM = 5;
    localparam logic [15:0] PRESENT = 16'b1011;
    localparam logic [15:0] MEM = 16'b0010;
    localparam logic [31:0] WIN = {16'(PRESENT & MEM), 16'(PRESENT & ~MEM)};

    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    logic m_req[NM], m_mem[NM], m_gnt[NM], m_err[NM], m_tx_vld[NM], m_rx_vld[NM];
    logic [3:0] m_idx[NM];
    logic m_tx[NM], m_rx[NM];
    logic s_rx_vld[32], s_tx_vld[32];
    logic s_rx[32], s_tx[32];

    sbus_xbar #(
        .N(NM),
        .PRESENT(WIN)
    ) x (
        .clk,
        .rst_n,
        .m_req,
        .m_idx,
        .m_mem,
        .m_gnt,
        .m_err,
        .m_tx_vld,
        .m_tx,
        .m_rx_vld,
        .m_rx,
        .s_rx_vld,
        .s_rx,
        .s_tx_vld,
        .s_tx
    );

    int adr_errs[32];
    for (genvar s = 0; s < 32; s++) begin : t
        if (WIN[s]) begin : on
            localparam int DW = (s == 3) ? 16 : 32;
            localparam int AW = (s >= 16) ? 22 : 10;
            localparam bit ERRW = (s == 0);
            logic stb, we, ack;
            logic [3:0] sel;
            logic [AW+1:0] adr;
            logic [DW-1:0] wdat, rdat;
            logic wbeat, d;
            logic [4:0] bidx;
            sbus_port #(
                .DW(DW),
                .AW(AW)
            ) u (
                .clk,
                .rst_n,
                .rx_vld(s_rx_vld[s]),
                .rx(s_rx[s]),
                .tx_vld(s_tx_vld[s]),
                .tx(s_tx[s]),
                .stb,
                .we,
                .sel,
                .adr,
                .wbeat,
                .d,
                .rbeat(),
                .bidx,
                .rsp_end(),
                .ack,
                .err(ERRW && adr[5:2] == 4'hf),
                .q(rdat[bidx])
            );
            always_ff @(posedge clk) if (wbeat) wdat <= {d, wdat[DW-1:1]};
            mem_periph #(
                .SEED(s % 16 + 1),
                .DW  (DW),
                .AW  (AW)
            ) m (
                .clk,
                .rst_n,
                .stb,
                .we,
                .sel,
                .adr,
                .wdat,
                .rdat,
                .ack,
                .adr_errs(adr_errs[s])
            );
        end else begin : off
            assign s_tx_vld[s] = 0;
            assign s_tx[s] = 0;
            assign adr_errs[s] = 0;
        end
    end

    integer e[NM], d[NM];
    logic hammer = 0;
    integer g0[NM], wmax[NM], wcur[NM];
    always_ff @(posedge clk)
        if (!hammer) begin
            for (int m = 0; m < NM; m++) begin
                g0[m]   <= 0;
                wmax[m] <= 0;
                wcur[m] <= 0;
            end
        end else
            for (int m = 0; m < NM; m++) begin
                if (m_gnt[m] && m_idx[m] == 0 && !m_mem[m]) begin
                    g0[m]   <= g0[m] + 1;
                    wcur[m] <= 0;
                end else if (m_req[m]) begin
                    for (int o = 0; o < NM; o++)
                    if (o != m && m_gnt[o] && m_idx[o] == 0 && !m_mem[o]) begin
                        wcur[m] <= wcur[m] + 1;
                        if (wcur[m] + 1 > wmax[m]) wmax[m] <= wcur[m] + 1;
                    end
                end
            end
    for (genvar m = 0; m < NM; m++) begin : ms
        logic [31:0] adr, wdt, buf2;
        logic [3:0] sel;
        logic we, stb, ack, err, sh, sd, bad;
        sbus_master u (
            .clk,
            .rst_n,
            .wb_adr(adr),
            .wb_sel(sel),
            .wb_we(we),
            .wb_stb(stb),
            .ifetch(1'b0),
            .wb_ack(ack),
            .rdt(),
            .idle(),
            .wb_err(err),
            .sh(sh),
            .sd(sd),
            .sq(buf2[0]),
            .req(m_req[m]),
            .idx(m_idx[m]),
            .mem(m_mem[m]),
            .loc(),
            .gnt(m_gnt[m]),
            .err(m_err[m]),
            .tx_vld(m_tx_vld[m]),
            .tx(m_tx[m]),
            .rx_vld(m_rx_vld[m]),
            .rx(m_rx[m])
        );

        integer seed, k, s2;
        logic [31:0] r, expd, mask;
        logic [31:0] shadow[4][16];
        initial
            for (s2 = 0; s2 < 4; s2++)
            for (k = 0; k < 16; k++)
            shadow[s2][k] = ((m * 16 + k) * 32'h9e3779b1 ^ (s2 + 1)) & (s2 == 3 ? 32'hffff : 32'hffffffff);

        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                stb <= 0;
                seed = m * 7919 + 13;
                e[m] <= 0;
                d[m] <= 0;
            end else begin
                if (sh) buf2 <= {sd, buf2[31:1]};
                if (stb && (ack || err)) begin
                    stb  <= 0;
                    d[m] <= d[m] + 1;
                    if (err != bad) begin
                        e[m] <= e[m] + 1;
                        if (e[m] < 3) $display("m%0d adr %h: err %0d, expected %0d", m, adr, err, bad);
                    end else if (!we && !bad && buf2 !== expd) begin
                        e[m] <= e[m] + 1;
                        if (e[m] < 3) $display("m%0d adr %h got %h exp %h", m, adr, buf2, expd);
                    end
                end else if (!stb) begin
                    r = $random(seed);
                    if (hammer) begin
                        r[3:0]   = 4'h1;
                        r[13:10] = 4'h0;
                        r[9:8]   = 2'd0;
                        r[25:22] = 4'h0;
                        r[29:26] = 4'h1;
                    end
                    if (r[3:0] != 0) begin
                        s2 = r[9:8];
                        stb <= 1;
                        we <= r[7];
                        sel <= r[20] ? 4'hf : r[19:16];
                        wdt = $random(seed);
                        buf2 <= wdt;
                        begin
                            logic [11:0] lo;
                            logic        other, out;
                            lo = 12'({m[2:0], r[13:10], 2'b00});
                            other = (r[25:22] == 1);
                            out = (r[29:26] == 0);
                            if (out) adr <= {4'hc, 4'(s2), upper(lo[11:2]), lo};
                            else if (MEM[s2] ^ other) adr <= {4'h8, 4'(s2), upper(lo[11:2]), lo};
                            else adr <= {16'h4000, 4'(s2), lo};
                            bad <= !PRESENT[s2] || out || other ||
                                   (s2 == 0 && r[13:10] == 4'hf && !hammer);
                        end
                        if (PRESENT[s2] && r[29:26] != 0 && r[25:22] != 1) begin
                            expd = shadow[s2][r[13:10]];
                            if (r[7]) begin
                                mask = {{8{r[20] | r[19]}}, {8{r[20] | r[18]}}, {8{r[20] | r[17]}}, {8{r[20] | r[16]}}};
                                if (s2 == 3) mask &= 32'hffff;
                                shadow[s2][r[13:10]] = (expd & ~mask) | (wdt & mask);
                            end
                        end
                    end
                end
            end
    end

    integer errs, done;
    always_comb begin
        errs = 0;
        done = 0;
        for (int m = 0; m < NM; m++) begin
            errs += e[m];
            done += d[m];
        end
    end

    initial begin
        repeat (3) @(negedge clk);
        rst_n = 1;
        repeat (200000) @(negedge clk);
        $display("%0d transactions, %0d bad reads, %0d bad addresses", done, errs, adr_errs[17]);
        if (errs != 0 || adr_errs[17] != 0 || done < 1000) $fatal(1, "FAIL");
        hammer = 1;
        repeat (50000) @(negedge clk);
        begin
            int gmin, gmax, wworst;
            gmin = g0[0]; gmax = g0[0]; wworst = 0;
            for (int m = 0; m < NM; m++) begin
                $display("hammer: master %0d %0d grants, longest wait %0d", m, g0[m], wmax[m]);
                if (g0[m] < gmin) gmin = g0[m];
                if (g0[m] > gmax) gmax = g0[m];
                if (wmax[m] > wworst) wworst = wmax[m];
            end
            if (gmin < 100 || gmax - gmin > 2 || wworst > NM - 1) $fatal(1, "FAIL: unfair");
        end
        if (errs != 0) $fatal(1, "FAIL");
        $display("PASS");
        $finish;
    end
endmodule

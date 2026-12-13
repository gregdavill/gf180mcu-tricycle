`timescale 1ns / 1ns
`default_nettype none

module sbus_wave_tb;
    localparam int N = 2;
    localparam logic [31:0] PRESENT = 32'b011;

    logic clk = 1'b0, rst_n = 1'b0;
    always #10 clk = ~clk;
    int scen = 0;

    logic m_req[N], m_mem[N], m_gnt[N], m_err[N], m_tx_vld[N], m_tx[N], m_rx_vld[N], m_rx[N];
    logic [3:0] m_idx[N];
    logic s_rx_vld[32], s_rx[32], s_tx_vld[32], s_tx[32];

    sbus_xbar #(
        .N(N),
        .PRESENT(PRESENT)
    ) u_xbar (
        .clk, .rst_n,
        .m_req, .m_idx, .m_mem, .m_gnt, .m_err, .m_tx_vld, .m_tx, .m_rx_vld, .m_rx,
        .s_rx_vld, .s_rx, .s_tx_vld, .s_tx
    );

    wire       busy0 = u_xbar.busy[0];
    wire [1:0] own0 = u_xbar.own[0];
    wire [31:0] reg3 = t[0].on.regs[3];

    for (genvar m = 0; m < N; m++) begin : ms
        logic [31:0] adr, buf2;
        logic [ 3:0] sel;
        logic we, stb, ack, err, sh, sd, idle;
        sbus_master u (
            .clk, .rst_n,
            .wb_adr(adr), .wb_sel(sel), .wb_we(we), .wb_stb(stb), .ifetch(1'b0),
            .wb_ack(ack), .rdt(), .idle(idle), .wb_err(err),
            .sh(sh), .sd(sd), .sq(buf2[0]),
            .req(m_req[m]), .idx(m_idx[m]), .mem(m_mem[m]), .loc(),
            .gnt(m_gnt[m]), .err(m_err[m]),
            .tx_vld(m_tx_vld[m]), .tx(m_tx[m]), .rx_vld(m_rx_vld[m]), .rx(m_rx[m])
        );
        always @(posedge clk) if (sh) buf2 <= {sd, buf2[31:1]};
        always @(posedge clk) if (ack || err) stb <= 1'b0;
        initial begin
            stb = 1'b0; we = 1'b0; sel = 4'hf; adr = '0; buf2 = '0;
        end
    end

    for (genvar s = 0; s < 32; s++) begin : t
        if (PRESENT[s]) begin : on
            localparam int WAIT = (s == 1) ? 6 : 0;
            logic stb, we, ack, wbeat, d, rbeat, rsp_end, err;
            logic [3:0] sel;
            logic [11:0] adr;
            logic [4:0] bidx;
            logic [31:0] wdat, rdat;
            logic [31:0] regs[16];
            int wcnt;
            sbus_port #(.AW(10), .DW(32)) u (
                .clk, .rst_n,
                .rx_vld(s_rx_vld[s]), .rx(s_rx[s]), .tx_vld(s_tx_vld[s]), .tx(s_tx[s]),
                .stb, .we, .sel, .adr, .wbeat, .d, .rbeat, .bidx, .rsp_end,
                .ack, .err, .q(rdat[bidx])
            );
            assign err = (s == 1) && adr[5:2] == 4'hf;
            always_ff @(posedge clk) if (wbeat) wdat <= {d, wdat[31:1]};
            always_ff @(posedge clk or negedge rst_n)
                if (!rst_n) begin
                    ack  <= 1'b0;
                    wcnt <= 0;
                end else begin
                    ack <= 1'b0;
                    if (stb && !ack) begin
                        if (wcnt == WAIT) begin
                            ack  <= 1'b1;
                            wcnt <= 0;
                            rdat <= regs[adr[5:2]];
                            if (we)
                                for (int b = 0; b < 4; b++)
                                    if (sel[b]) regs[adr[5:2]][b*8+:8] <= wdat[b*8+:8];
                        end else wcnt <= wcnt + 1;
                    end
                end
            initial for (int k = 0; k < 16; k++) regs[k] = 32'h1234_5678 + k * 32'h1111_1111;
        end else begin : off
            assign s_tx_vld[s] = 1'b0;
            assign s_tx[s] = 1'b0;
        end
    end

    task automatic access(input int m, input logic [31:0] a, input logic w,
                          input logic [3:0] bs, input logic [31:0] dat);
        @(posedge clk);
        case (m)
            0: begin ms[0].adr <= a; ms[0].we <= w; ms[0].sel <= bs; ms[0].buf2 <= dat; ms[0].stb <= 1'b1; end
            1: begin ms[1].adr <= a; ms[1].we <= w; ms[1].sel <= bs; ms[1].buf2 <= dat; ms[1].stb <= 1'b1; end
        endcase
    endtask

    task automatic quiet(input int n);
        do @(posedge clk); while (ms[0].stb || ms[1].stb || !ms[0].idle || !ms[1].idle);
        repeat (n) @(posedge clk);
    endtask

    initial begin
`ifdef VCD
        $dumpfile(`VCD);
`else
        $dumpfile("sbus.vcd");
`endif
        $dumpvars(0, sbus_wave_tb);
        repeat (3) @(posedge clk);
        rst_n <= 1'b1;
        repeat (4) @(posedge clk);
        scen <= 1; access(0, 32'h4000_0004, 1'b0, 4'hf, 32'h0); quiet(6);
        scen <= 2; access(0, 32'h4000_0008, 1'b1, 4'hf, 32'hCAFE_F00D); quiet(6);
        scen <= 3; access(0, 32'h4000_000E, 1'b1, 4'b0100, 32'h00A5_0000); quiet(6);
        scen <= 4; access(0, 32'h4000_1004, 1'b0, 4'hf, 32'h0); quiet(6);
        scen <= 5; access(0, 32'h4000_2000, 1'b0, 4'hf, 32'h0); quiet(6);
        scen <= 6; access(0, 32'h4000_103C, 1'b0, 4'hf, 32'h0); quiet(6);
        scen <= 7;
        fork
            access(0, 32'h4000_0004, 1'b0, 4'hf, 32'h0);
            access(1, 32'h4000_0010, 1'b0, 4'hf, 32'h0);
        join
        quiet(6);
        scen <= 0;
        repeat (4) @(posedge clk);
        $finish;
    end
endmodule

`default_nettype wire

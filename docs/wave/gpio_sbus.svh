task automatic sbus(input bit w, input logic [11:0] a, input logic [3:0] s,
                    input logic [31:0] dat, output logic [31:0] r);
    logic [14:0] hdr;
    hdr = {a[11:2], s, w};
    for (int i = 0; i < 15; i++) begin
        rx_vld <= 1'b1;
        rx     <= hdr[i];
        @(posedge clk);
    end
    if (w) begin
        for (int i = 0; i < 32; i++) begin
            rx_vld <= 1'b1;
            rx     <= dat[i];
            @(posedge clk);
        end
    end
    rx_vld <= 1'b0;
    rx     <= 1'b0;
    r = 0;
    while (!tx_vld) @(posedge clk);
    for (int i = 0; tx_vld; i++) begin
        if (i < 32) r[i] = tx;
        @(posedge clk);
    end
endtask

task automatic sb_wr(input logic [11:0] a, input logic [31:0] dat, input logic [3:0] s = 4'hf);
    logic [31:0] r;
    sbus(1'b1, a, s, dat, r);
endtask

task automatic sb_rd(input logic [11:0] a, output logic [31:0] r);
    sbus(1'b0, a, 4'hf, 32'd0, r);
endtask

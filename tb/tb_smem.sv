`timescale 1ns / 1ps
`default_nettype none

module tb_smem #(
  parameter int AW   = 10,
  parameter int WAIT = 1,
  parameter bit ERR  = 1'b0
) (
  input  wire  clk,
  input  wire  rst_n,
  input  wire  rx_vld,
  input  wire  rx,
  output logic tx_vld,
  output logic tx,
  input  wire  dbg,
  output logic dbg_seen
);
  logic stb, we, wbeat, d, rbeat, ack, q;
  logic [3:0] sel;
  logic [AW+1:0] adr;
  logic [4:0] bidx;
  sbus_port #(
    .AW(AW),
    .DW(32)
  ) u_port (
    .clk    (clk),
    .rst_n  (rst_n),
    .rx_vld (rx_vld),
    .rx     (rx),
    .tx_vld (tx_vld),
    .tx     (tx),
    .stb    (stb),
    .we     (we),
    .sel    (sel),
    .adr    (adr),
    .wbeat  (wbeat),
    .d      (d),
    .rbeat  (rbeat),
    .bidx   (bidx),
    .rsp_end(),
    .ack    (ack),
    .err    (ERR),
    .q      (q)
  );
  logic [31:0] mem[256];
  logic [31:0] wd;
  int w;
  always_ff @(posedge clk) begin
    if (wbeat) begin
      wd[bidx] <= d;
    end
  end
  assign q = mem[adr[9:2]][bidx];
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ack <= 0;
      w   <= 0;
    end else begin
      ack <= 0;
      if (stb && !ack) begin
        if (w == WAIT) begin
          ack      <= 1;
          w        <= 0;
          dbg_seen <= dbg;
          if (we) begin
            for (int b = 0; b < 4; b++) begin
              if (sel[b]) begin
                mem[adr[9:2]][8*b+:8] <= wd[8*b+:8];
              end
            end
          end
        end else begin
          w <= w + 1;
        end
      end
    end
  end
endmodule

`default_nettype wire

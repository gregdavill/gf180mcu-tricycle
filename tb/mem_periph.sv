module mem_periph #(
  parameter int SEED = 1,
  parameter int DW   = 32,
  parameter int AW   = 10
) (
  input  logic          clk,
  rst_n,
  stb,
  we,
  input  logic [   3:0] sel,
  input  logic [AW+1:0] adr,
  input  logic [DW-1:0] wdat,
  output logic [DW-1:0] rdat,
  output logic          ack,
  output int            adr_errs
);
  import sbus_tb_pkg::*;
  logic [DW-1:0] mem[1024];
  logic [3:0] wait_n;
  integer k;
  initial begin
    for (k = 0; k < 1024; k++) begin
      mem[k] = DW'(k * 32'h9e3779b1 ^ SEED);
    end
  end
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ack      <= 0;
      wait_n   <= 0;
      adr_errs <= 0;
    end else begin
      ack <= 0;
      if (stb && !ack && AW > 10 && 24'(adr) >> 12 != upper(adr[11:2])) begin
        adr_errs <= adr_errs + 1;
      end
      if (stb && !ack) begin
        if (wait_n == 0) begin
          ack  <= 1;
          rdat <= mem[adr[11:2]];
          if (we) begin
            for (int b = 0; b < DW / 8; b++) begin
              if (sel[b]) begin
                mem[adr[11:2]][b*8+:8] <= wdat[b*8+:8];
              end
            end
          end
          wait_n <= 4'($urandom % 6);
        end else begin
          wait_n <= wait_n - 1;
        end
      end
    end
  end
endmodule

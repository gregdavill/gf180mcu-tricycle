// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module i2c (
  input logic clk_i,
  input logic rst_n,

  input  logic rx_vld,
  input  logic rx,
  output logic tx_vld,
  output logic tx,

  output logic scl_oe,
  output logic sda_oe,
  input  logic scl_i,
  input  logic sda_i,
  output logic irq,
  output logic busy
);

  // -- SBUS interface ---------------------------------------------------------
  logic stb_i, we_i, ack_o, wbeat, rbeat, d, q, rsp_end;
  logic [3:0] sel_i;
  logic [11:0] adr_i;
  logic [4:0] bidx;

  sbus_port #(
    .AW(10),
    .DW(16)
  ) u_port (
    .clk    (clk_i),
    .rst_n  (rst_n),
    .rx_vld (rx_vld),
    .rx     (rx),
    .tx_vld (tx_vld),
    .tx     (tx),
    .stb    (stb_i),
    .we     (we_i),
    .sel    (sel_i),
    .adr    (adr_i),
    .wbeat  (wbeat),
    .d      (d),
    .rbeat  (rbeat),
    .bidx   (bidx),
    .rsp_end(rsp_end),
    .ack    (ack_o),
    .err    (1'b0),
    .q      (q)
  );

  // -- Register fields --------------------------------------------------------
  logic ie, done, nack, al, held, to, bbusy;
  logic [7:0] div;
  logic [7:0] tout;
  logic [7:0] sr;
  logic c_start, c_write, c_read, c_stop, c_nack;
  logic dat_ok;

  // -- Register decoding ------------------------------------------------------
  wire [1:0] reg_adr = adr_i[3:2];
  wire reg_ok = (adr_i[11:4] == '0);
  wire bsel = sel_i[bidx[4:3]];
  wire wr = wbeat && bsel && reg_ok;
  wire is_cmd = reg_ok && reg_adr == 2'd0;
  wire start = stb_i && !ack_o && we_i && is_cmd && dat_ok;

  typedef enum logic [1:0] {
    S_START,
    S_BIT,
    S_STOP,
    S_WAIT
  } step_t;
  step_t step;
  logic [7:0] qc;
  logic [1:0] ph;
  logic [3:0] bc;
  logic [1:0] scl_s, sda_s;
  wire scl = scl_s[1];
  wire sda = sda_s[1];
  logic [13:0] tc;
  logic stall_q;

  // -- Bus conditions ---------------------------------------------------------
  wire bus_start = scl && scl_s[0] && sda && !sda_s[0];
  wire bus_stop = scl && scl_s[0] && !sda && sda_s[0];
  wire scl_edge = scl ^ scl_s[0];

  wire is_wr = c_write;
  wire ack_b = (bc == 4'd8);
  wire [3:0] nb = bc + 4'd1;
  wire bit_0 = !is_wr || sr[7];
  wire bit_n = (nb == 4'd8) ? (is_wr || c_nack) : (!is_wr || sr[7]);

  wire scl_wait = (ph == 2'd1 || ph == 2'd2) && !scl;
  wire bus_nf = step == S_WAIT && (bbusy || !scl || !sda || bus_start);
  wire stall = busy && (step == S_WAIT ? bus_nf : scl_wait);
  wire q_end = busy && qc == 8'd0 && !stall && !stall_q;
  wire t_out = stall && tout != 8'd0 && tc[13:6] == tout;
  wire sample = q_end && step == S_BIT && ph == 2'd1;

  // -- Transfer engine --------------------------------------------------------
  always_ff @(posedge clk_i or negedge rst_n) begin
    if (!rst_n) begin
      ack_o   <= 1'b0;
      ie      <= 1'b0;
      div     <= 8'h7C;
      tout    <= 8'hA0;
      to      <= 1'b0;
      bbusy   <= 1'b0;
      tc      <= '0;
      stall_q <= 1'b0;
      done    <= 1'b0;
      nack    <= 1'b0;
      al      <= 1'b0;
      dat_ok  <= 1'b0;
      busy    <= 1'b0;
      held    <= 1'b0;
      c_start <= 1'b0;
      c_write <= 1'b0;
      c_read  <= 1'b0;
      c_stop  <= 1'b0;
      c_nack  <= 1'b0;
      step    <= S_START;
      qc      <= '0;
      ph      <= '0;
      bc      <= '0;
      scl_oe  <= 1'b0;
      sda_oe  <= 1'b0;
      scl_s   <= 2'b11;
      sda_s   <= 2'b11;
    end else begin
      ack_o <= stb_i && !ack_o;
      scl_s <= {scl_s[0], scl_i};
      sda_s <= {sda_s[0], sda_i};
      if (wr) begin
        case (reg_adr)
          2'd0: begin
            if (bidx == 5'd0) begin
              dat_ok <= !busy;
            end
            if (dat_ok) begin
              case (bidx)
                5'd8:    c_start <= d;
                5'd9:    c_write <= d;
                5'd10:   c_read <= d;
                5'd11:   c_stop <= d;
                5'd12:   c_nack <= d;
                default: ;
              endcase
            end
          end
          2'd1: begin
            if (bidx == 5'd2 && d) begin
              al <= 1'b0;
            end
            if (bidx == 5'd3 && d) begin
              done <= 1'b0;
            end
            if (bidx == 5'd5 && d) begin
              to <= 1'b0;
            end
          end
          2'd2: begin
            if (bidx == 5'd0) begin
              ie <= d;
            end
            if (bidx[4:3] == 2'd1) begin
              tout[bidx[2:0]] <= d;
            end
          end
          default: begin
            if (bidx[4:3] == 2'd0) begin
              div[bidx[2:0]] <= d;
            end
          end
        endcase
      end

      if (wr && reg_adr == 2'd1 && bidx == 5'd6 && d) begin
        bbusy <= 1'b0;
      end
      if (bus_start) begin
        bbusy <= 1'b1;
      end else if (bus_stop) begin
        bbusy <= 1'b0;
      end

      stall_q <= stall;
      if (!stall || (step == S_WAIT && scl_edge)) begin
        tc <= '0;
      end else if (qc == 8'd0) begin
        tc <= tc + 14'd1;
      end

      if (start) begin
        busy <= 1'b1;
        done <= 1'b0;
        qc   <= div;
        bc   <= '0;
        ph   <= 2'd0;
        if (c_write || c_read) begin
          nack <= 1'b0;
        end
        if (c_start) begin
          if (held) begin
            step <= S_START;
          end else begin
            step <= S_WAIT;
          end
          sda_oe <= 1'b0;
        end else if (c_write || c_read) begin
          step   <= S_BIT;
          sda_oe <= !bit_0;
        end else if (c_stop) begin
          step   <= S_STOP;
          sda_oe <= 1'b1;
        end else begin
          busy <= 1'b0;
          done <= 1'b1;
        end
      end else if (busy && t_out && step == S_WAIT && scl && sda) begin
        bbusy <= 1'b0;
        tc    <= '0;
      end else if (busy && t_out) begin
        to     <= 1'b1;
        busy   <= 1'b0;
        done   <= 1'b1;
        held   <= 1'b0;
        scl_oe <= 1'b0;
        sda_oe <= 1'b0;
      end else if (busy) begin
        if (qc == 8'd0 || (stall_q && !stall)) begin
          qc <= div;
        end else begin
          qc <= qc - 8'd1;
        end
        if (step == S_WAIT && bus_nf) begin
          ph <= 2'd0;
        end
        if (q_end && step == S_WAIT) begin
          ph <= ph + 2'd1;
          if (ph == 2'd3) begin
            step <= S_START;
            ph   <= 2'd1;
          end
        end else if (q_end) begin
          qc <= div;
          ph <= ph + 2'd1;
          case (ph)
            2'd0: scl_oe <= 1'b0;
            2'd1: begin
              case (step)
                S_START: sda_oe <= 1'b1;
                S_STOP:  sda_oe <= 1'b0;
                default: begin
                  if (ack_b) begin
                    if (is_wr) begin
                      nack <= sda;
                    end
                  end else if (is_wr && sr[7] && !sda) begin
                    al     <= 1'b1;
                    busy   <= 1'b0;
                    done   <= 1'b1;
                    held   <= 1'b0;
                    sda_oe <= 1'b0;
                  end
                end
              endcase
            end
            2'd2: begin
              if (step == S_STOP) begin
                held <= 1'b0;
              end else begin
                scl_oe <= 1'b1;
              end
            end
            default: begin
              if (step == S_START) begin
                held <= 1'b1;
              end
              if (step == S_BIT && !ack_b) begin
                bc     <= nb;
                sda_oe <= !bit_n;
              end else if (step != S_STOP && (c_write || c_read) && step == S_START) begin
                step   <= S_BIT;
                sda_oe <= !bit_0;
              end else if (step != S_STOP && c_stop) begin
                step   <= S_STOP;
                sda_oe <= 1'b1;
              end else begin
                busy <= 1'b0;
                done <= 1'b1;
                if (step == S_BIT) begin
                  sda_oe <= 1'b0;
                end
              end
            end
          endcase
        end
      end
    end
  end

  always_ff @(posedge clk_i) begin
    if (wr && reg_adr == 2'd0 && bidx[4:3] == 2'd0 && (bidx == 5'd0 ? !busy : dat_ok)) begin
      sr[bidx[2:0]] <= d;
    end else if (start && c_read && !c_write) begin
      sr <= 8'hFF;
    end else if (sample && !ack_b) begin
      sr <= {sr[6:0], sda};
    end
  end

  // -- Register read ----------------------------------------------------------
  logic [15:0] rd;
  always_comb begin
    case (reg_adr)
      2'd0:    rd = {8'd0, sr};
      2'd1:    rd = {9'd0, bbusy, to, held, done, al, nack, busy};
      2'd2:    rd = {tout, 7'd0, ie};
      default: rd = {8'd0, div};
    endcase
  end
  assign q   = reg_ok && !bidx[4] && rd[bidx[3:0]];

  // -- Interrupts -------------------------------------------------------------
  assign irq = ie && done;

  logic _unused;
  assign _unused = &{1'b0, adr_i[1:0], rsp_end, rbeat};

endmodule

`default_nettype wire

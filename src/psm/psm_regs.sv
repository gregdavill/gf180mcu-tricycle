// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_regs #(
  parameter  int unsigned       NUM_PINS    = 16,
  parameter  int unsigned       IMEM_DEPTH  = 128,
  parameter  int unsigned       FIFO_DEPTH  = 128,
  parameter  int unsigned       XY_WIDTH    = 16,
  parameter  bit                WITH_DBG    = 1'b1,
  parameter  bit                WITH_MEMWIN = 1'b1,
  parameter  logic        [1:0] STREAM_RST  = 2'b00,
  localparam int unsigned       NP          = NUM_PINS,
  localparam int unsigned       PCW         = $clog2(IMEM_DEPTH),
  localparam int unsigned       CW          = $clog2(FIFO_DEPTH) + 1,
  localparam int unsigned       XW          = XY_WIDTH
) (
  input logic clk,
  input logic rst_n,

  input  logic        reg_req,
  input  logic        reg_we,
  input  logic [11:0] reg_addr,
  input  logic [31:0] reg_wdata,
  output logic        reg_ack,
  output logic [31:0] reg_rdata,

  input  logic        mem_req,
  input  logic        mem_we,
  input  logic [23:0] mem_addr,
  input  logic [ 3:0] mem_sel,
  input  logic [31:0] mem_wdata,
  output logic        mem_ack,
  output logic [31:0] mem_rdata,

  input  logic        txs_valid,
  input  logic [31:0] txs_data,
  output logic        txs_ready,
  output logic        tx_dreq,
  output logic        rxs_valid,
  output logic [31:0] rxs_data,
  input  logic        rxs_ready,
  output logic        rx_dreq,

  output logic [1:0] irq_o,

  output psm_pkg::cfg_t           cfg,
  output logic                    en,
  output logic                    xmode,
  output logic                    exec_v_next,
  output logic                    xmode_next,
  output logic                    decide_next,
  output logic                    step,
  output logic                    restart,
  output logic          [   31:0] exec_word_next,
  input  logic                    exec_take,
  input  logic                    exec_busy,
  input  logic                    illegal_halt,
  input  logic          [    4:0] flags_set,
  output logic          [    7:0] irqf_set,
  output logic          [    7:0] irqf_clr,
  input  logic          [    7:0] irqf,
  input  logic          [PCW-1:0] pc,
  input  logic                    stalled,
  input  logic          [ XW-1:0] dbg_x,
  input  logic          [ XW-1:0] dbg_y,
  input  logic          [   31:0] dbg_osr,
  input  logic          [   31:0] dbg_isr,
  input  logic          [    5:0] dbg_ocnt,
  input  logic          [    5:0] dbg_icnt,
  input  logic          [ XW-1:0] dbg_steps,

  output logic           imem_we,
  output logic [PCW-1:0] imem_a1,
  output logic [   31:0] imem_d1,
  output logic           imem_rd,
  output logic [PCW-1:0] imem_ra,
  input  logic [   31:0] imem_q2,

  output logic          tx_push,
  output logic [  31:0] tx_wdata,
  input  logic [CW-1:0] tx_used,
  output logic          tx_flush,

  output logic          rx_pop,
  input  logic [CW-1:0] rx_avail,
  input  logic [  31:0] rx_head,
  output logic          rx_flush
);

  localparam int unsigned DEPTH = FIFO_DEPTH;

  logic _unused;
  assign _unused = ^{reg_addr[1:0], mem_addr[1:0], dbg_x, dbg_y, dbg_steps};

  // -- Register fields --------------------------------------------------------
  logic en_q, tx_src_q, rx_snk_q, step_q, exec_v_q, halt_ill_q, xmode_q;
  logic [31:0] exec_q;
  logic [1:0] clk_src_q;
  logic [15:0] div_q;
  logic [5:0] flags_q;
  logic [12:0] inte_q;
  logic [7:0] tx_thr_q, rx_thr_q;
  logic [31:0] execctrl_q, shiftctrl_q, pinctrl_q, sidectrl_q, rstctrl_q;
  logic [NP-1:0] od_q, byp_q;
  logic memmode_q;
  logic imrd_q;
  logic mw_hdr_q;
  logic [1:0] irq_q;

  // -- Config decoding --------------------------------------------------------
  always_comb begin
    cfg.div         = (div_q == '0) ? 16'd1 : div_q;
    cfg.wrap_bot    = execctrl_q[6:0];
    cfg.wrap_top    = execctrl_q[14:8];
    cfg.start       = execctrl_q[22:16];
    cfg.jmp_pin     = execctrl_q[28:24];
    cfg.out_left    = shiftctrl_q[0];
    cfg.in_left     = shiftctrl_q[1];
    cfg.autopull    = shiftctrl_q[2];
    cfg.autopush    = shiftctrl_q[3];
    cfg.tx_nostall  = shiftctrl_q[4];
    cfg.rx_nostall  = shiftctrl_q[5];
    cfg.pull_thr    = (shiftctrl_q[12:8] == '0) ? 6'd32 : 6'(shiftctrl_q[12:8]);
    cfg.push_thr    = (shiftctrl_q[20:16] == '0) ? 6'd32 : 6'(shiftctrl_q[20:16]);
    cfg.in_dly      = shiftctrl_q[25:24];
    cfg.wide        = shiftctrl_q[27:26];
    cfg.out_base    = pinctrl_q[4:0];
    cfg.out_count   = 6'(pinctrl_q[9:5]) + 6'd1;
    cfg.in_base     = pinctrl_q[14:10];
    cfg.set_base    = pinctrl_q[19:15];
    cfg.set_count   = 5'(pinctrl_q[23:20]) + 5'd1;
    cfg.rst_pin     = rstctrl_q[4:0];
    cfg.rst_en      = rstctrl_q[8];
    cfg.rst_pol     = rstctrl_q[9];
    cfg.rst_push    = rstctrl_q[10];
    cfg.lane_pin    = sidectrl_q[19:0];
    cfg.lane_en     = sidectrl_q[23:20];
    cfg.lane_idle   = sidectrl_q[27:24];
    cfg.od          = 32'(od_q);
    cfg.sync_bypass = 32'(byp_q);
  end

  // -- Access decoding --------------------------------------------------------
  logic busy, locked, is_imem, wr, rd, commit;
  logic [11:0] ra;
  logic reg_tx_push, reg_rx_pop, lock_flag;

  assign busy    = step_q || (exec_v_q && !exec_take) || exec_busy;
  assign locked  = en_q || busy;
  assign ra      = {reg_addr[11:2], 2'b00};
  assign is_imem = reg_addr[11:9] == 3'b010;
  assign wr      = reg_req && reg_we;
  assign rd      = reg_req && !reg_we;

  // -- Access acknowledge -----------------------------------------------------
  always_comb begin
    reg_ack     = 1'b1;
    reg_tx_push = 1'b0;
    reg_rx_pop  = 1'b0;
    if (reg_req && !is_imem && ra == psm_pkg::R_TXF && reg_we && !tx_src_q) begin
      reg_ack     = tx_used < CW'(DEPTH);
      reg_tx_push = reg_ack;
    end
    if (reg_req && !is_imem && ra == psm_pkg::R_RXF && !reg_we && !rx_snk_q) begin
      reg_ack    = rx_avail != '0;
      reg_rx_pop = reg_ack;
    end
    if (rd && is_imem) begin
      reg_ack = imrd_q;
    end
    if (rd && !is_imem && ra >= psm_pkg::R_DBG_XY && ra <= psm_pkg::R_DBG_CNT &&
        (step_q || exec_v_q || exec_busy)) begin
      reg_ack = 1'b0;
    end
  end
  assign commit  = reg_req && reg_ack;

  assign imem_rd = rd && is_imem && !en_q;
  assign imem_ra = reg_addr[PCW+1:2];
  assign imem_we = commit && wr && is_imem;
  assign imem_a1 = reg_addr[PCW+1:2];
  assign imem_d1 = reg_wdata;

  // -- Config lock ------------------------------------------------------------
  always_comb begin
    lock_flag = 1'b0;
    if (commit && wr && !is_imem) begin
      case (ra)
        psm_pkg::R_CLKCTRL, psm_pkg::R_EXECCTRL, psm_pkg::R_SHIFTCTRL, psm_pkg::R_PINCTRL,
            psm_pkg::R_SIDECTRL, psm_pkg::R_PIN_OD, psm_pkg::R_MEMCTRL, psm_pkg::R_SYNC_BYP,
            psm_pkg::R_RSTCTRL, psm_pkg::R_STREAM:
        lock_flag = locked;
        psm_pkg::R_TXF: lock_flag = tx_src_q;
        psm_pkg::R_EXEC: lock_flag = (exec_v_q && !exec_take) || exec_busy;
        default: ;
      endcase
    end
    if (commit && rd && !is_imem && ra == psm_pkg::R_RXF) begin
      lock_flag = rx_snk_q;
    end
  end

  // -- Control writes ---------------------------------------------------------
  logic ctrl_wr, wr_ok;
  assign ctrl_wr = commit && wr && !is_imem && ra == psm_pkg::R_CTRL;
  assign wr_ok   = commit && wr && !is_imem && !lock_flag;

  logic en_d, exec_v_d;
  assign en_d = ctrl_wr ? reg_wdata[0] : (en_q && !illegal_halt);
  assign exec_v_d = (wr_ok && ra == psm_pkg::R_EXEC) || (exec_v_q && !exec_take);

  assign en = en_q;
  assign xmode = xmode_q;
  assign exec_v_next = exec_v_d;
  assign xmode_next = exec_v_d && !en_d;
  assign decide_next = (en_d || (ctrl_wr && reg_wdata[2] && !reg_wdata[0] && !en_q)) && !xmode_next;
  assign step = step_q;
  assign exec_word_next = (wr_ok && ra == psm_pkg::R_EXEC) ? reg_wdata : exec_q;
  assign restart = ctrl_wr && ((reg_wdata[0] && !en_q) || reg_wdata[1]);
  logic stream_wr;
  assign stream_wr = wr_ok && ra == psm_pkg::R_STREAM;
  assign tx_flush = (ctrl_wr && reg_wdata[3] && !en_q && !reg_wdata[0]) ||
      (stream_wr && reg_wdata[0] != tx_src_q);
  assign rx_flush = (ctrl_wr && reg_wdata[4] && !en_q && !reg_wdata[0]) ||
      (stream_wr && reg_wdata[1] != rx_snk_q);
  assign irqf_set = (wr_ok && ra == psm_pkg::R_IRQF_SET) ? reg_wdata[7:0] : '0;
  assign irqf_clr = (wr_ok && ra == psm_pkg::R_IRQF) ? reg_wdata[7:0] : '0;

  // -- Register reads ---------------------------------------------------------
  always_comb begin
    reg_rdata = '0;
    if (is_imem) begin
      reg_rdata = imem_q2;
    end else begin
      case (ra)
        psm_pkg::R_CTRL: reg_rdata = {31'd0, en_q};
        psm_pkg::R_CLKCTRL: reg_rdata = {div_q, 14'd0, clk_src_q};
        psm_pkg::R_STATUS:
        reg_rdata = {
          8'(rx_avail), 8'(tx_used), 4'd0, busy, halt_ill_q, stalled, en_q, 1'b0, 7'(pc)
        };
        psm_pkg::R_FLAGS: reg_rdata = {26'd0, flags_q};
        psm_pkg::R_IRQF: reg_rdata = {24'd0, irqf};
        psm_pkg::R_INTE: reg_rdata = {19'd0, inte_q};
        psm_pkg::R_FIFOCTRL: reg_rdata = {8'd0, rx_thr_q, 8'd0, tx_thr_q};
        psm_pkg::R_EXECCTRL: reg_rdata = execctrl_q;
        psm_pkg::R_SHIFTCTRL: reg_rdata = shiftctrl_q;
        psm_pkg::R_PINCTRL: reg_rdata = pinctrl_q;
        psm_pkg::R_SIDECTRL: reg_rdata = sidectrl_q;
        psm_pkg::R_PIN_OD: reg_rdata = 32'(od_q);
        psm_pkg::R_RXF: reg_rdata = rx_snk_q ? '0 : rx_head;
        psm_pkg::R_MEMCTRL: reg_rdata = {31'd0, memmode_q};
        psm_pkg::R_SYNC_BYP: reg_rdata = 32'(byp_q);
        psm_pkg::R_RSTCTRL: reg_rdata = rstctrl_q;
        psm_pkg::R_STREAM: reg_rdata = {30'd0, rx_snk_q, tx_src_q};
        default: begin
          if (WITH_DBG) begin
            case (ra)
              psm_pkg::R_DBG_XY:  reg_rdata = {16'(dbg_y), 16'(dbg_x)};
              psm_pkg::R_DBG_OSR: reg_rdata = dbg_osr;
              psm_pkg::R_DBG_ISR: reg_rdata = dbg_isr;
              psm_pkg::R_DBG_CNT: reg_rdata = {16'(dbg_steps), 2'd0, dbg_icnt, 2'd0, dbg_ocnt};
              default:            ;
            endcase
          end
        end
      endcase
    end
  end

  // -- Memory window ----------------------------------------------------------
  logic mw_tx_push, mw_rx_pop, mw_lock;
  logic [31:0] mw_tx_data;

  if (WITH_MEMWIN) begin : g_memwin
    logic owned, room, data;
    assign owned = !tx_src_q && !rx_snk_q;
    assign room  = tx_used < CW'(DEPTH) && !reg_tx_push;
    assign data  = rx_avail != '0 && !reg_rx_pop;
    always_comb begin
      mem_ack    = 1'b0;
      mw_tx_push = 1'b0;
      mw_rx_pop  = 1'b0;
      mw_lock    = 1'b0;
      mw_tx_data = mem_wdata;
      if (mem_req) begin
        if (!owned) begin
          mem_ack = 1'b1;
          mw_lock = 1'b1;
        end else if (!memmode_q) begin
          if (mem_we) begin
            mem_ack    = room;
            mw_tx_push = room;
          end else begin
            mem_ack   = data;
            mw_rx_pop = data;
          end
        end else if (!mw_hdr_q) begin
          mw_tx_data = {mem_we, 3'd0, mem_sel, mem_addr[23:2], 2'b00};
          mw_tx_push = room;
        end else if (mem_we) begin
          mem_ack    = room;
          mw_tx_push = room;
        end else begin
          mem_ack   = data;
          mw_rx_pop = data;
        end
      end
    end
    assign mem_rdata = (owned && !mem_we) ? rx_head : '0;
  end else begin : g_no_memwin
    assign mem_ack   = mem_req;
    assign mem_rdata = '0;
    logic _unused_mw;
    assign _unused_mw = ^{mem_we, mem_addr, mem_sel, mem_wdata};
    assign mw_tx_push = 1'b0;
    assign mw_rx_pop  = 1'b0;
    assign mw_lock    = 1'b0;
    assign mw_tx_data = '0;
  end

  // -- FIFO handshakes --------------------------------------------------------
  assign txs_ready = tx_src_q && tx_used < CW'(DEPTH);
  assign rxs_valid = rx_snk_q && rx_avail != '0;
  assign rxs_data  = rx_head;

  assign tx_push   = tx_src_q ? (txs_valid && txs_ready) : (reg_tx_push || mw_tx_push);
  assign tx_wdata  = tx_src_q ? txs_data : (reg_tx_push ? reg_wdata : mw_tx_data);
  assign rx_pop    = rx_snk_q ? (rxs_valid && rxs_ready) : (reg_rx_pop || mw_rx_pop);

  assign tx_dreq   = tx_used <= CW'(tx_thr_q);
  assign rx_dreq   = rx_avail >= CW'(rx_thr_q);

  // -- Register writes --------------------------------------------------------
  logic [4:0] cause;
  assign cause = {|flags_q, rx_avail >= CW'(rx_thr_q), tx_used <= CW'(tx_thr_q), irqf[1:0]};
  assign irq_o = irq_q;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      en_q        <= 1'b0;
      xmode_q     <= 1'b0;
      tx_src_q    <= STREAM_RST[0];
      rx_snk_q    <= STREAM_RST[1];
      step_q      <= 1'b0;
      exec_v_q    <= 1'b0;
      exec_q      <= '0;
      halt_ill_q  <= 1'b0;
      clk_src_q   <= '0;
      div_q       <= '0;
      flags_q     <= '0;
      inte_q      <= '0;
      tx_thr_q    <= '0;
      rx_thr_q    <= '0;
      execctrl_q  <= 32'h0000_7F00;
      shiftctrl_q <= '0;
      pinctrl_q   <= '0;
      sidectrl_q  <= '0;
      rstctrl_q   <= '0;
      od_q        <= '0;
      byp_q       <= '0;
      memmode_q   <= 1'b0;
      imrd_q      <= 1'b0;
      mw_hdr_q    <= 1'b0;
      irq_q       <= '0;
    end else begin
      step_q   <= 1'b0;
      imrd_q   <= rd && is_imem && !imrd_q;
      en_q     <= en_d;
      exec_v_q <= exec_v_d;
      xmode_q  <= xmode_next;
      if (illegal_halt) begin
        halt_ill_q <= 1'b1;
      end

      if (mem_req && mem_ack) begin
        mw_hdr_q <= 1'b0;
      end else if (mw_tx_push && memmode_q && !mw_hdr_q) begin
        mw_hdr_q <= 1'b1;
      end

      flags_q <= (flags_q | {lock_flag || mw_lock, flags_set})
          & ~((wr_ok && ra == psm_pkg::R_FLAGS) ? reg_wdata[5:0] : 6'd0);

      if (ctrl_wr) begin
        if (reg_wdata[2] && !reg_wdata[0] && !en_q) begin
          step_q <= 1'b1;
        end
        if (restart) begin
          halt_ill_q <= 1'b0;
        end
      end

      if (wr_ok) begin
        case (ra)
          psm_pkg::R_CLKCTRL: begin
            clk_src_q <= reg_wdata[1:0];
            div_q     <= reg_wdata[31:16];
          end
          psm_pkg::R_INTE:      inte_q <= {reg_wdata[12:8], 3'd0, reg_wdata[4:0]};
          psm_pkg::R_FIFOCTRL: begin
            tx_thr_q <= reg_wdata[7:0];
            rx_thr_q <= reg_wdata[23:16];
          end
          psm_pkg::R_EXECCTRL:  execctrl_q <= reg_wdata & 32'h1F7F_7F7F;
          psm_pkg::R_SHIFTCTRL: shiftctrl_q <= reg_wdata & 32'h0F1F_1F3F;
          psm_pkg::R_PINCTRL:   pinctrl_q <= reg_wdata & 32'h00FF_FFFF;
          psm_pkg::R_SIDECTRL:  sidectrl_q <= reg_wdata & 32'h0FFF_FFFF;
          psm_pkg::R_PIN_OD:    od_q <= reg_wdata[NP-1:0];
          psm_pkg::R_EXEC:      exec_q <= reg_wdata;
          psm_pkg::R_MEMCTRL:   memmode_q <= reg_wdata[0];
          psm_pkg::R_SYNC_BYP:  byp_q <= reg_wdata[NP-1:0];
          psm_pkg::R_RSTCTRL:   rstctrl_q <= reg_wdata & 32'h0000_071F;
          psm_pkg::R_STREAM: begin
            tx_src_q <= reg_wdata[0];
            rx_snk_q <= reg_wdata[1];
          end
          default:              ;
        endcase
      end

      irq_q <= {|(cause & inte_q[12:8]), |(cause & inte_q[4:0])};
    end
  end

endmodule

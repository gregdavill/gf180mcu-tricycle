// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_core #(
  parameter  int unsigned NUM_PINS   = 16,
  parameter  int unsigned IMEM_DEPTH = 128,
  parameter  int unsigned FIFO_DEPTH = 128,
  parameter  int unsigned XY_WIDTH   = 16,
  localparam int unsigned NP         = NUM_PINS,
  localparam int unsigned PCW        = $clog2(IMEM_DEPTH),
  localparam int unsigned CW         = $clog2(FIFO_DEPTH) + 1,
  localparam int unsigned XW         = XY_WIDTH
) (
  input logic clk,
  input logic rst_n,

  input psm_pkg::cfg_t cfg,

  input  logic        en,
  input  logic        step,
  input  logic        restart,
  input  logic        xmode,
  input  logic        exec_v_next,
  input  logic        xmode_next,
  input  logic        decide_next,
  input  logic [31:0] exec_word_next,
  output logic        exec_take,
  output logic        exec_busy,
  output logic        illegal_halt,
  output logic [ 4:0] flags_set,
  input  logic [ 7:0] irqf_set,
  input  logic [ 7:0] irqf_clr,
  output logic [ 7:0] irqf,

  output logic [PCW-1:0] imem_a2,
  input  logic [   31:0] imem_q2,
  input  logic           imem_bus,
  input  logic           imem_we,
  input  logic [PCW-1:0] imem_wa,

  input  logic [CW-1:0] tx_avail,
  input  logic          tx_empty0,
  input  logic          tx_empty1,
  input  logic [  31:0] tx_head,
  output logic          tx_pop,

  input  logic [CW-1:0] rx_used,
  input  logic          rx_pop,
  input  logic          rx_flush,
  output logic          rx_push,
  output logic [  31:0] rx_wdata,

  output logic [NP-1:0] pin_o_rise,
  output logic [NP-1:0] pin_o_fall,
  output logic [NP-1:0] pin_oe,
  input  logic [NP-1:0] pin_i_rise,
  input  logic [NP-1:0] pin_i_fall,

  output logic [PCW-1:0] pc,
  output logic           stalled,
  output logic [ XW-1:0] dbg_x,
  output logic [ XW-1:0] dbg_y,
  output logic [   31:0] dbg_osr,
  output logic [   31:0] dbg_isr,
  output logic [    5:0] dbg_ocnt,
  output logic [    5:0] dbg_icnt,
  output logic [ XW-1:0] dbg_steps
);

  // -- State registers --------------------------------------------------------
  localparam int unsigned DEPTH = FIFO_DEPTH;
  localparam int unsigned PB    = $clog2(NP);

  logic [PCW-1:0] pc_q;
  logic cur_v_q;
  logic cur_forced_q;
  logic fresh_q;
  logic forced_q;
  logic [31:0] instr_q;
  logic ppx_q;
  logic xmode_e_q;
  logic step_busy_q;
  logic [3:0] kq;
  logic [15:0] jq;
  logic pre_q;
  logic [3:0] dly_q;
  logic wait_q;
  logic [XW-1:0] steps_q;
  logic wait_armed_q;
  logic irq_set_q;
  logic in_rst_q;
  logic stall_q;
  logic [XW-1:0] x_q, y_q;
  logic [31:0] osr_q, isr_q;
  logic [5:0] ocnt_q, icnt_q;
  logic [NP-1:0] pin_r_q, pin_f_q, pindir_q;
  logic [3:0] lane_r_q, lane_f_q;
  logic [7:0] irqf_q;
  logic rxw_v_q, rxw_pp_q;
  logic [31:0] rxw_q;

  // -- Input sampling ---------------------------------------------------------
  logic [NP-1:0] rstream, rrot, frot;
  logic [31:0] ir_next;
  logic ir_v, jpin;
  logic sf_v, sr_v, ap0, ap1, pending;
  logic [1:0] sf_aux, sf_w, sr_aux, sr_w;
  logic [XW-1:0] s_x;
  logic [5:0] cnt0, cnt1;

  psm_pin_in #(
    .NUM_PINS(NP)
  ) u_pin_in (
    .clk        (clk),
    .rst_n      (rst_n),
    .sync_bypass(cfg.sync_bypass[NP-1:0]),
    .in_base    (cfg.in_base[PB-1:0]),
    .pin_i_rise (pin_i_rise),
    .pin_i_fall (pin_i_fall),
    .rstream    (rstream),
    .rrot       (rrot),
    .frot       (frot)
  );

  // -- Clock phase timing -----------------------------------------------------
  logic [15:0] t_m1, t_a, t_b, t_c;
  always_ff @(posedge clk) begin
    t_m1 <= cfg.div - 16'd1;
    t_a  <= 16'((17'(cfg.div) + 17'd1) >> 1);
    t_b  <= cfg.div >> 1;
    t_c  <= (cfg.div - 16'd1) >> 1;
  end

  // -- Receive path -----------------------------------------------------------
  logic decide;
  logic [CW:0] rxc0;
  logic [2:0] rx_lt;
  logic [1:0] r_rxk;
  logic r_room, r_pp, r_pushed, r_overrun, r_flush;
  logic [31:0] r_isr, r_word, r_v;
  logic [5:0] r_icnt;
  logic r_rxw_v, r_rxw_pp;
  logic [31:0] r_rxw;
  logic [1:0] r_saux, r_sw;

  assign decide = (en || step) && !xmode;
  assign rxc0   = (CW + 1)'(rx_used) + (CW + 1)'(rxw_v_q && !rxw_pp_q);

  always_comb begin
    r_rxk     = '0;
    r_room    = rx_lt[0];
    r_pp      = rxw_v_q && rxw_pp_q;
    r_pushed  = 1'b0;
    r_overrun = 1'b0;
    r_flush   = 1'b0;
    r_isr     = isr_q;
    r_icnt    = icnt_q;
    r_word    = '0;
    r_v       = '0;
    r_saux    = '0;
    r_sw      = '0;
    r_rxw_v   = rxw_v_q && rxw_pp_q;
    r_rxw_pp  = rxw_pp_q;
    r_rxw     = rxw_q;

    if (ppx_q && r_room) begin
      r_flush  = 1'b1;
      r_rxw_v  = 1'b0;
      r_rxw_pp = 1'b0;
      r_rxk    = r_rxk + 1'b1;
      r_room   = rx_lt[r_rxk];
      r_pp     = 1'b0;
    end

    for (int s = 0; s < 2; s++) begin
      if (s == 0 ? sf_v : sr_v) begin
        r_saux = (s == 0) ? sf_aux : sr_aux;
        r_sw   = (s == 0) ? sf_w : sr_w;
        case (r_saux)
          psm_pkg::AUX_PINS: r_v = 32'((s == 0) ? frot : rrot);
          psm_pkg::AUX_X:    r_v = 32'(s_x);
          default:           r_v = '0;
        endcase
        r_isr = psm_pkg::shl(
          r_isr,
          cfg.in_left ? r_v : psm_pkg::top(
            psm_pkg::bitrev(r_v), r_sw, cfg.wide
          ),
          r_sw,
          cfg.wide
        );
        r_icnt = (s == 0) ? cnt0 : cnt1;
        if (s == 0 ? ap0 : ap1) begin
          r_word = cfg.in_left ? r_isr : psm_pkg::bitrev(r_isr);
          r_isr  = '0;
          if (r_room) begin
            if (!r_pushed) begin
              r_rxw_v  = 1'b1;
              r_rxw_pp = 1'b0;
              r_rxw    = r_word;
              r_pushed = 1'b1;
              r_rxk    = r_rxk + 1'b1;
              r_room   = rx_lt[r_rxk];
            end else begin
              r_overrun = 1'b1;
            end
          end else begin
            r_overrun = 1'b1;
            if (!cfg.rx_nostall && !r_pp && !r_pushed) begin
              r_rxw_v  = 1'b1;
              r_rxw_pp = 1'b1;
              r_rxw    = r_word;
              r_pushed = 1'b1;
              r_pp     = 1'b1;
            end
          end
        end
      end
    end
  end

  // -- Receive hold or decide -------------------------------------------------
  logic [31:0] h_isr;
  logic [5:0] h_icnt;
  logic h_rxw_v, h_room;
  assign h_isr   = isr_q;
  assign h_icnt  = icnt_q;
  assign h_rxw_v = rxw_v_q && rxw_pp_q;
  assign h_room  = rx_lt[0];

  logic [31:0] d_isr, d_rxw;
  logic [5:0] d_icnt;
  logic d_rxw_v, d_rxw_pp, d_room, d_pushed, d_overrun, d_flush;
  assign d_isr     = decide ? r_isr : h_isr;
  assign d_icnt    = decide ? r_icnt : h_icnt;
  assign d_rxw_v   = decide ? r_rxw_v : h_rxw_v;
  assign d_rxw_pp  = decide ? r_rxw_pp : rxw_pp_q;
  assign d_rxw     = decide ? r_rxw : rxw_q;
  assign d_room    = decide ? r_room : h_room;
  assign d_pushed  = decide && r_pushed;
  assign d_overrun = decide && r_overrun;
  assign d_flush   = decide && r_flush;

  // -- Instruction execute ----------------------------------------------------
  logic [PCW-1:0] e_pc;
  logic e_cur_v, e_cur_forced, e_step_busy, e_wait, e_wait_armed, e_irq_set, e_pre;
  logic [3:0] e_k, e_dly;
  logic [15:0] e_j;
  logic [XW-1:0] e_steps, e_x, e_y;
  logic [31:0] e_osr, e_isr;
  logic [5:0] e_ocnt, e_icnt;
  logic [3:0] e_lane_r, e_lane_f;
  logic [7:0] e_irqf;
  logic e_rxw_v, e_rxw_pp;
  logic [31:0] e_rxw;
  logic [1:0] e_mode;
  logic e_first, e_second;
  logic [4:0] e_fl;
  logic e_tx_pop, e_pw_v, e_pw_d, e_in_start, e_in_req, e_mov_pc;
  logic [PB-1:0] pw_base;
  logic [5:0] pw_cnt;
  logic [31:0] pw_r, pw_f;
  logic [31:0] instr;
  logic [3:0] op;
  logic [11:0] a;
  logic fresh, forced, tx_empty;

  assign fresh    = fresh_q;
  assign forced   = forced_q;
  assign instr    = instr_q;
  assign op       = instr[31:28];
  assign a        = instr[11:0];
  assign tx_empty = (tx_avail == '0);

  logic [31:0] v, v0, v1;
  logic [3:0] idly;
  logic [5:0] w;
  logic [1:0] e_rxk;
  logic e_room, e_pushed, blocked, done, jumped, take, lgt1, mrev;
  logic [PCW-1:0] next_pc;
  assign idly = instr[27:24];

  always_comb begin
    e_pc         = pc_q;
    e_cur_v      = 1'b1;
    e_cur_forced = forced;
    e_step_busy  = step_busy_q;
    e_k          = kq;
    e_j          = jq;
    e_pre        = pre_q;
    e_dly        = dly_q;
    e_wait       = wait_q;
    e_steps      = steps_q;
    e_wait_armed = wait_armed_q;
    e_irq_set    = irq_set_q;
    e_x          = x_q;
    e_y          = y_q;
    e_osr        = osr_q;
    e_isr        = r_isr;
    e_ocnt       = ocnt_q;
    e_icnt       = r_icnt;
    e_lane_r     = lane_r_q;
    e_lane_f     = lane_f_q;
    e_irqf       = irqf_q;
    e_rxw_v      = r_rxw_v;
    e_rxw_pp     = r_rxw_pp;
    e_rxw        = r_rxw;
    e_rxk        = r_rxk;
    e_room       = r_room;
    e_pushed     = r_pushed;
    e_mode       = psm_pkg::M_HALT;
    e_first      = 1'b1;
    e_second     = 1'b1;
    e_fl         = {1'b0, 2'b00, r_overrun, 1'b0};
    e_tx_pop     = 1'b0;
    e_pw_v       = 1'b0;
    e_pw_d       = 1'b0;
    e_in_start   = 1'b0;
    e_in_req     = 1'b0;
    e_mov_pc     = 1'b0;
    pw_base      = '0;
    pw_cnt       = '0;
    pw_r         = '0;
    pw_f         = '0;
    v            = '0;
    v0           = '0;
    v1           = '0;
    w            = '0;
    blocked      = 1'b0;
    done         = 1'b0;
    jumped       = 1'b0;
    take         = 1'b0;
    lgt1         = 1'b0;
    mrev         = 1'b0;
    next_pc      = pc_q;

    if (fresh) begin
      if (!(op == psm_pkg::OP_WAIT && a[7])) begin
        for (int l = 0; l < 4; l++) begin
          if (instr[14+3*l]) begin
            e_lane_r[l] = instr[13+3*l];
            e_lane_f[l] = instr[12+3*l];
          end
        end
      end
      e_steps      = (a[4:0] != '0) ? XW'(a[4:0] - 5'd1) : y_q;
      e_wait_armed = 1'b0;
      e_irq_set    = 1'b0;
    end

    if (!xmode_e_q) begin
      case (op)
        psm_pkg::OP_WAIT: begin
          case (a[10:9])
            psm_pkg::WAIT_IRQ: blocked = e_irqf[a[2:0]] != a[11];
            psm_pkg::WAIT_PIN: blocked = psm_pkg::bit_at(32'(rstream), a[4:0]) != a[11];
            default: begin
              if (psm_pkg::bit_at(32'(rstream), a[4:0]) != a[11]) begin
                e_wait_armed = 1'b1;
                blocked      = 1'b1;
              end else begin
                blocked = !e_wait_armed;
              end
            end
          endcase
        end
        psm_pkg::OP_SHIFT: begin
          if (r_pp) begin
            blocked = 1'b1;
          end else if (a[11] && cfg.autopull && e_ocnt >= cfg.pull_thr && tx_empty) begin
            e_fl[psm_pkg::F_TX_UNDERRUN] = 1'b1;
            blocked                      = !cfg.tx_nostall;
          end
        end
        psm_pkg::OP_FIFO: begin
          if (!a[11]) begin
            if (pending) begin
              blocked = 1'b1;
            end else if (a[10] && e_icnt == '0) begin
              blocked = 1'b0;
            end else begin
              blocked = a[9] && !e_room;
            end
          end else begin
            if (a[10] && e_ocnt < cfg.pull_thr) begin
              blocked = 1'b0;
            end else begin
              blocked = a[9] && tx_empty;
            end
          end
        end
        psm_pkg::OP_MOV:
        blocked = (a[6:4] == psm_pkg::MOV_ISR || a[11:9] == psm_pkg::MOV_ISR) && pending;
        psm_pkg::OP_IRQ: begin
          if (a[11:10] == 2'd2) begin
            if (!e_irq_set) begin
              e_irqf[a[2:0]] = 1'b1;
              e_irq_set      = 1'b1;
            end
            blocked = e_irqf[a[2:0]];
          end
        end
        default: ;
      endcase
    end

    if (blocked) begin
      e_mode = psm_pkg::M_STALL;
    end else begin
      e_mode      = psm_pkg::M_RUN;
      lgt1        = (op == psm_pkg::OP_WAIT) ? (idly != '0) : (idly != '0 || cfg.div != 16'd1);
      e_k         = '0;
      e_j         = '0;
      e_pre       = (op == psm_pkg::OP_WAIT);
      e_dly       = idly;
      e_wait      = (op == psm_pkg::OP_WAIT);
      e_step_busy = lgt1;
      e_first     = 1'b1;
      e_second    = lgt1;
      e_in_start  = !xmode_e_q;
      next_pc     = PCW'(psm_pkg::seq(7'(pc_q), cfg.wrap_top, cfg.wrap_bot));
      done        = 1'b1;

      case (op)
        psm_pkg::OP_JMP: begin
          case (a[11:8])
            4'd0:    take = 1'b1;
            4'd1:    take = (e_x == '0);
            4'd2: begin
              take = (e_x != '0);
              e_x  = e_x - 1'b1;
            end
            4'd3:    take = (e_y == '0);
            4'd4: begin
              take = (e_y != '0);
              e_y  = e_y - 1'b1;
            end
            4'd5:    take = (e_x != e_y);
            4'd6:    take = jpin;
            4'd7:    take = !jpin;
            4'd8:    take = e_ocnt < cfg.pull_thr;
            4'd9:    take = tx_empty;
            4'd10:   take = !tx_empty;
            4'd11:   take = !rx_lt[0];
            default: e_fl[psm_pkg::F_ILLEGAL] = 1'b1;
          endcase
          if (take) begin
            next_pc = a[PCW-1:0];
          end
          jumped = take;
        end

        psm_pkg::OP_WAIT: begin
          if (a[7]) begin
            for (int l = 0; l < 4; l++) begin
              if (instr[14+3*l]) begin
                e_lane_r[l] = instr[13+3*l];
                e_lane_f[l] = instr[12+3*l];
              end
            end
          end
          if (a[10:9] == psm_pkg::WAIT_IRQ && a[8]) begin
            e_irqf[a[2:0]] = 1'b0;
          end
        end

        psm_pkg::OP_SHIFT: begin
          w = psm_pkg::width(a[9:8], cfg.wide);
          if (a[11]) begin
            if (cfg.autopull && e_ocnt >= cfg.pull_thr) begin
              e_osr    = tx_empty ? '0 : (cfg.out_left ? tx_head : psm_pkg::bitrev(tx_head));
              e_tx_pop = !tx_empty;
              e_ocnt   = '0;
            end
            for (int k = 0; k < 2; k++) begin
              if (k == 0 || a[7]) begin
                v = cfg.out_left ? psm_pkg::top(e_osr, a[9:8], cfg.wide) :
                    psm_pkg::bitrev(e_osr) & psm_pkg::wmask(w);
                e_osr = psm_pkg::shl(e_osr, '0, a[9:8], cfg.wide);
                e_ocnt = (7'(e_ocnt) + 7'(w) > 7'd32) ? 6'd32 : e_ocnt + w;
                if (k == 0) begin
                  v0 = v;
                end
                v1 = v;
              end
            end
            case (a[6:5])
              psm_pkg::AUX_PINS: begin
                e_pw_v  = 1'b1;
                pw_base = cfg.out_base[PB-1:0];
                pw_cnt  = w;
                pw_r    = v0;
                pw_f    = v1;
              end
              psm_pkg::AUX_PINDIRS: begin
                e_pw_d  = 1'b1;
                pw_base = cfg.out_base[PB-1:0];
                pw_cnt  = w;
                pw_r    = v1;
              end
              psm_pkg::AUX_X: e_x = v1[XW-1:0];
              default:        ;
            endcase
          end
          e_in_req = a[10];
          if (e_steps != '0) begin
            e_steps = e_steps - 1'b1;
            done    = 1'b0;
          end
        end

        psm_pkg::OP_FIFO: begin
          if (!a[11]) begin
            if (!(a[10] && e_icnt == '0)) begin
              if (!e_room) begin
                e_fl[psm_pkg::F_PUSH_DROP] = 1'b1;
              end else if (!e_pushed) begin
                e_rxw_v  = 1'b1;
                e_rxw_pp = 1'b0;
                e_rxw    = cfg.in_left ? e_isr : psm_pkg::bitrev(e_isr);
                e_pushed = 1'b1;
                e_rxk    = e_rxk + 1'b1;
              end else begin
                e_fl[psm_pkg::F_RX_OVERRUN] = 1'b1;
              end
              e_isr  = '0;
              e_icnt = '0;
            end
          end else begin
            if (!(a[10] && e_ocnt < cfg.pull_thr)) begin
              if (tx_empty) begin
                e_osr                       = cfg.out_left ? 32'(e_x) : psm_pkg::bitrev(32'(e_x));
                e_fl[psm_pkg::F_PULL_EMPTY] = 1'b1;
              end else begin
                e_osr    = cfg.out_left ? tx_head : psm_pkg::bitrev(tx_head);
                e_tx_pop = 1'b1;
              end
              e_ocnt = '0;
            end
          end
        end

        psm_pkg::OP_MOV: begin
          case (a[6:4])
            psm_pkg::MOV_PINS:   v = 32'(rrot);
            psm_pkg::MOV_X:      v = 32'(e_x);
            psm_pkg::MOV_Y:      v = 32'(e_y);
            psm_pkg::MOV_NULL:   v = '0;
            psm_pkg::MOV_ISR:    v = e_isr;
            psm_pkg::MOV_OSR:    v = e_osr;
            psm_pkg::MOV_STATUS: v = {16'd0, 8'(rxc0 + (CW + 1)'(e_rxk)), 8'(tx_avail)};
            default:             v = {24'd0, e_irqf};
          endcase
          case (a[8:7])
            2'd1:    v = ~v;
            2'd3:    v = {v[7:0], v[15:8], v[23:16], v[31:24]};
            default: ;
          endcase
          mrev = (a[6:4] == psm_pkg::MOV_ISR && !cfg.in_left) ^
              (a[6:4] == psm_pkg::MOV_OSR && !cfg.out_left) ^ (a[8:7] == 2'd2) ^
              (a[11:9] == psm_pkg::MOV_ISR && !cfg.in_left) ^
              (a[11:9] == psm_pkg::MOV_OSR && !cfg.out_left);
          if (mrev) begin
            v = psm_pkg::bitrev(v);
          end
          case (a[11:9])
            psm_pkg::MOV_PINS, psm_pkg::MOV_PINDIRS: begin
              e_pw_v  = a[11:9] == psm_pkg::MOV_PINS;
              e_pw_d  = a[11:9] == psm_pkg::MOV_PINDIRS;
              pw_base = cfg.out_base[PB-1:0];
              pw_cnt  = cfg.out_count;
              pw_r    = v;
              pw_f    = v;
            end
            3'd2:    e_x = v[XW-1:0];
            3'd3:    e_y = v[XW-1:0];
            psm_pkg::MOV_ISR: begin
              e_isr  = v;
              e_icnt = '0;
            end
            psm_pkg::MOV_OSR: begin
              e_osr  = v;
              e_ocnt = '0;
            end
            psm_pkg::MOV_PC: begin
              next_pc  = v[PCW-1:0];
              jumped   = 1'b1;
              e_mov_pc = !xmode_e_q && !lgt1;
            end
            default: e_fl[psm_pkg::F_ILLEGAL] = 1'b1;
          endcase
        end

        psm_pkg::OP_SET: begin
          case (a[11:10])
            2'd0, 2'd1: begin
              e_pw_v  = a[11:10] == 2'd0;
              e_pw_d  = a[11:10] == 2'd1;
              pw_base = cfg.set_base[PB-1:0];
              pw_cnt  = 6'(cfg.set_count);
              pw_r    = 32'(a[9:0]);
              pw_f    = 32'(a[9:0]);
            end
            2'd2:    e_x = XW'(a[9:0]);
            default: e_y = XW'(a[9:0]);
          endcase
        end

        psm_pkg::OP_IRQ: begin
          if (a[11:10] == 2'd0) begin
            e_irqf[a[2:0]] = 1'b1;
          end
          if (a[11:10] == 2'd1) begin
            e_irqf[a[2:0]] = 1'b0;
          end
        end

        default: ;
      endcase

      if (done) begin
        if (forced && !xmode_e_q) begin
          e_pc = jumped ? next_pc : pc_q;
        end else begin
          e_pc = next_pc;
        end
        e_cur_v      = 1'b0;
        e_cur_forced = 1'b0;
      end
    end

    if (xmode_e_q) begin
      e_mode = psm_pkg::M_HALT;
      e_pc = (op == psm_pkg::OP_JMP || (op == psm_pkg::OP_MOV && a[11:9] == psm_pkg::MOV_PC)) ?
          next_pc : pc_q;
      e_step_busy = 1'b0;
      e_cur_v = 1'b0;
      e_cur_forced = 1'b0;
    end
  end

  // -- Next state selection ---------------------------------------------------
  logic prst, begin_ok, pr_push;
  logic [3:0] c_k;
  logic [15:0] c_j;
  logic c_first, c_second, c_last;
  assign prst = cfg.rst_en && psm_pkg::bit_at(32'(rstream), cfg.rst_pin) == cfg.rst_pol;
  assign begin_ok = !(fresh && !forced && !ir_v) && !(fresh && op > psm_pkg::OP_IRQ);
  assign pr_push = !in_rst_q && cfg.rst_push && r_icnt != '0 && r_room && !r_pushed;
  assign c_k = pre_q ? '0 : (jq == t_m1) ? kq + 1'b1 : kq;
  assign c_j = (pre_q || jq == t_m1) ? '0 : jq + 1'b1;
  assign {c_first, c_second, c_last} = psm_pkg::halves(
      c_k, c_j, dly_q, wait_q, t_m1, t_a, t_b, t_c
  );

  logic [PCW-1:0] n_pc;
  logic n_cur_v, n_cur_forced, n_step_busy, n_wait, n_wait_armed, n_irq_set;
  logic n_in_rst, n_pre;
  logic [3:0] n_k, n_dly;
  logic [15:0] n_j;
  logic [XW-1:0] n_steps, n_x, n_y;
  logic [31:0] n_osr, n_isr;
  logic [5:0] n_ocnt, n_icnt;
  logic [3:0] n_lane_r, n_lane_f;
  logic [7:0] n_irqf;
  logic n_rxw_v, n_rxw_pp;
  logic [31:0] n_rxw;
  logic [1:0] mode;
  logic first, second;
  logic [4:0] fl;
  logic in_start, in_req;
  logic inst;

  always_comb begin
    n_pc         = pc_q;
    n_cur_v      = cur_v_q;
    n_cur_forced = cur_forced_q;
    n_step_busy  = step_busy_q;
    n_k          = kq;
    n_j          = jq;
    n_pre        = pre_q;
    n_dly        = dly_q;
    n_wait       = wait_q;
    n_steps      = steps_q;
    n_wait_armed = wait_armed_q;
    n_irq_set    = irq_set_q;
    n_in_rst     = in_rst_q;
    n_x          = x_q;
    n_y          = y_q;
    n_osr        = osr_q;
    n_isr        = d_isr;
    n_ocnt       = ocnt_q;
    n_icnt       = d_icnt;
    n_lane_r     = lane_r_q;
    n_lane_f     = lane_f_q;
    n_irqf       = irqf_q;
    n_rxw_v      = d_rxw_v;
    n_rxw_pp     = d_rxw_pp;
    n_rxw        = d_rxw;
    mode         = psm_pkg::M_HALT;
    first        = 1'b1;
    second       = 1'b1;
    fl           = {1'b0, 2'b00, d_overrun, 1'b0};
    tx_pop       = 1'b0;
    exec_take    = 1'b0;
    illegal_halt = 1'b0;
    in_start     = 1'b0;
    in_req       = 1'b0;
    inst         = 1'b0;

    if (decide) begin
      if (prst) begin
        if (!in_rst_q && cfg.rst_push && n_icnt != '0 && d_room) begin
          if (!d_pushed) begin
            n_rxw_v  = 1'b1;
            n_rxw_pp = 1'b0;
            n_rxw    = cfg.in_left ? n_isr : psm_pkg::bitrev(n_isr);
          end else begin
            fl[psm_pkg::F_RX_OVERRUN] = 1'b1;
          end
        end
        n_in_rst = 1'b1;
        mode     = psm_pkg::M_HALT;
        n_lane_r = cfg.lane_idle;
        n_lane_f = cfg.lane_idle;
      end else begin
        n_in_rst = 1'b0;

        if (step_busy_q) begin
          mode            = psm_pkg::M_RUN;
          n_pre           = 1'b0;
          n_k             = c_k;
          n_j             = c_j;
          {first, second} = {c_first, c_second};
          n_step_busy     = !c_last;
        end else begin
          if (fresh && forced) begin
            exec_take = 1'b1;
          end
          if (fresh && !forced && !ir_v) begin
            mode = psm_pkg::M_STALL;
          end else if (fresh && op > psm_pkg::OP_IRQ) begin
            fl[psm_pkg::F_ILLEGAL] = 1'b1;
            illegal_halt           = 1'b1;
            mode                   = psm_pkg::M_HALT;
          end else begin
            inst = 1'b1;
          end
        end
      end
    end else if (xmode) begin
      exec_take = 1'b1;
      inst      = 1'b1;
    end

    if (inst) begin
      n_pc         = e_pc;
      n_cur_v      = e_cur_v;
      n_cur_forced = e_cur_forced;
      n_step_busy  = e_step_busy;
      n_k          = e_k;
      n_j          = e_j;
      n_pre        = e_pre;
      n_dly        = e_dly;
      n_wait       = e_wait;
      n_steps      = e_steps;
      n_wait_armed = e_wait_armed;
      n_irq_set    = e_irq_set;
      n_x          = e_x;
      n_y          = e_y;
      n_osr        = e_osr;
      n_isr        = e_isr;
      n_ocnt       = e_ocnt;
      n_icnt       = e_icnt;
      n_lane_r     = e_lane_r;
      n_lane_f     = e_lane_f;
      n_irqf       = e_irqf;
      n_rxw_v      = e_rxw_v;
      n_rxw_pp     = e_rxw_pp;
      n_rxw        = e_rxw;
      mode         = e_mode;
      first        = e_first;
      second       = e_second;
      fl           = e_fl;
      tx_pop       = e_tx_pop;
      in_start     = e_in_start;
      in_req       = e_in_req;
    end
  end

  assign rx_push  = (rxw_v_q && !rxw_pp_q) || d_flush;
  assign rx_wdata = rxw_q;

  // -- Soft reset and FIFO levels ---------------------------------------------
  logic soft_rst;
  assign soft_rst = restart || (decide && n_in_rst);

  logic [5:0] u_lt;
  logic [2:0] rx_depth_lt;
  always_comb begin
    for (int s = -1; s <= 4; s++) begin
      u_lt[s+1] = int'(rx_used) < int'(DEPTH) - s;
    end
    for (int k = 0; k < 3; k++) begin
      rx_depth_lt[k] = DEPTH > k;
    end
  end

  // -- Selection stage --------------------------------------------------------
  logic [PCW-1:0] f_pc;
  logic [XW-1:0] f_x, f_y;
  logic [5:0] f_ocnt;
  logic [2:0] f_rx_lt;
  logic f_txe, f_mov_pc, f_soft_rst;
  logic [NP-1:0] s_pin_r;
  logic s_pw_v, s_pw_d, s_run, s_first, s_second;
  logic [3:0] s_lane_r, s_lane_f;
  psm_sel #(
    .NUM_PINS  (NP),
    .IMEM_DEPTH(IMEM_DEPTH),
    .XY_WIDTH  (XY_WIDTH)
  ) u_sel (
    .clk        (clk),
    .rst_n      (rst_n),
    .decide_next(decide_next),
    .xmode_next (xmode_next),
    .restart    (restart),
    .prst       (prst),
    .busy       (step_busy_q),
    .begin_ok   (begin_ok),
    .pr_push    (pr_push),
    .e_pc       (e_pc),
    .pc_q       (pc_q),
    .e_x        (e_x),
    .x_q        (x_q),
    .e_y        (e_y),
    .y_q        (y_q),
    .e_ocnt     (e_ocnt),
    .ocnt_q     (ocnt_q),
    .e_lane_r   (e_lane_r),
    .lane_r_q   (lane_r_q),
    .e_lane_f   (e_lane_f),
    .lane_f_q   (lane_f_q),
    .lane_idle  (cfg.lane_idle),
    .e_mode     (e_mode),
    .e_first    (e_first),
    .e_second   (e_second),
    .c_first    (c_first),
    .c_second   (c_second),
    .e_tx_pop   (e_tx_pop),
    .e_mov_pc   (e_mov_pc),
    .e_pw_v     (e_pw_v),
    .e_pw_d     (e_pw_d),
    .e_rxw_v    (e_rxw_v),
    .e_rxw_pp   (e_rxw_pp),
    .pin_r_q    (pin_r_q),
    .pin_f_q    (pin_f_q),
    .r_rxw_v    (r_rxw_v),
    .r_rxw_pp   (r_rxw_pp),
    .r_flush    (r_flush),
    .rxw_in     (rxw_v_q && !rxw_pp_q),
    .u_lt       (u_lt),
    .rx_pop     (rx_pop),
    .rx_flush   (rx_flush),
    .rx_depth_lt(rx_depth_lt),
    .tx_empty0  (tx_empty0),
    .tx_empty1  (tx_empty1),
    .f_pc       (f_pc),
    .f_x        (f_x),
    .f_y        (f_y),
    .f_ocnt     (f_ocnt),
    .f_txe      (f_txe),
    .f_rx_lt    (f_rx_lt),
    .f_mov_pc   (f_mov_pc),
    .f_soft_rst (f_soft_rst),
    .p_pin_r    (s_pin_r),
    .p_pw_v     (s_pw_v),
    .p_pw_d     (s_pw_d),
    .p_run      (s_run),
    .p_first    (s_first),
    .p_second   (s_second),
    .p_lane_r   (s_lane_r),
    .p_lane_f   (s_lane_f)
  );

  logic nx_cur_v, nx_cur_forced;
  assign nx_cur_v      = !soft_rst && n_cur_v;
  assign nx_cur_forced = !soft_rst && n_cur_forced;

  logic forced_d;
  assign forced_d = xmode_next || (nx_cur_v ? nx_cur_forced : exec_v_next);

  // -- Input line -------------------------------------------------------------
  psm_in_line #(
    .XY_WIDTH(XY_WIDTH)
  ) u_in_line (
    .clk       (clk),
    .rst_n     (rst_n),
    .cfg       (cfg),
    .decide    (decide),
    .clear     (soft_rst || xmode),
    .xmode_next(xmode_next),
    .start     (in_start),
    .start_in  (in_start && op == psm_pkg::OP_SHIFT && in_req),
    .in_ddr    (a[7]),
    .in_aux    (a[6:5]),
    .in_w      (a[9:8]),
    .run       (decide && mode == psm_pkg::M_RUN),
    .countdown (step_busy_q),
    .first     (first),
    .second    (second),
    .last      (!n_step_busy),
    .x         (x_q),
    .icnt      (icnt_q),
    .f_v       (sf_v),
    .f_aux     (sf_aux),
    .f_w       (sf_w),
    .r_v       (sr_v),
    .r_aux     (sr_aux),
    .r_w       (sr_w),
    .s_x       (s_x),
    .ap0       (ap0),
    .ap1       (ap1),
    .cnt0      (cnt0),
    .cnt1      (cnt1),
    .pending   (pending)
  );

  // -- Pin outputs ------------------------------------------------------------
  logic [NP-1:0] n_pin_r, n_pin_f, n_pindir;
  psm_pin_out #(
    .NUM_PINS(NP)
  ) u_pin_out (
    .cfg       (cfg),
    .pin_r     (s_pin_r),
    .pin_f     (pin_f_q),
    .pindir    (pindir_q),
    .pw_v      (s_pw_v),
    .pw_d      (s_pw_d),
    .pw_base   (pw_base),
    .pw_cnt    (pw_cnt),
    .pw_r      (pw_r),
    .pw_f      (pw_f),
    .hold_f    (xmode),
    .run       (s_run),
    .first     (s_first),
    .second    (s_second),
    .lane_r    (s_lane_r),
    .lane_f    (s_lane_f),
    .n_pin_r   (n_pin_r),
    .n_pin_f   (n_pin_f),
    .n_pindir  (n_pindir),
    .pin_o_rise(pin_o_rise),
    .pin_o_fall(pin_o_fall),
    .pin_oe    (pin_oe)
  );

  // -- Instruction fetch ------------------------------------------------------
  psm_fetch #(
    .IMEM_DEPTH(IMEM_DEPTH),
    .XY_WIDTH  (XY_WIDTH)
  ) u_fetch (
    .clk     (clk),
    .rst_n   (rst_n),
    .cfg     (cfg),
    .en      (en),
    .restart (restart),
    .soft_rst(f_soft_rst),
    .pc      (pc_q),
    .pc_next (f_pc),
    .mov_pc  (f_mov_pc),
    .fw_x    (f_x),
    .fw_y    (f_y),
    .fw_ocnt (f_ocnt),
    .fw_txe  (f_txe),
    .fw_rxf  (!f_rx_lt[0]),
    .fw_pin  (psm_pkg::bit_at(32'(rstream), cfg.jmp_pin)),
    .imem_a2 (imem_a2),
    .imem_q2 (imem_q2),
    .imem_bus(imem_bus),
    .imem_we (imem_we),
    .imem_wa (imem_wa),
    .ir_next (ir_next),
    .ir_v    (ir_v),
    .jpin    (jpin)
  );

  // -- Register update --------------------------------------------------------
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      pc_q         <= '0;
      cur_v_q      <= 1'b0;
      cur_forced_q <= 1'b0;
      fresh_q      <= 1'b1;
      forced_q     <= 1'b0;
      ppx_q        <= 1'b0;
      xmode_e_q    <= 1'b0;
      step_busy_q  <= 1'b0;
      kq           <= '0;
      jq           <= '0;
      pre_q        <= 1'b0;
      dly_q        <= '0;
      wait_q       <= 1'b1;
      steps_q      <= '0;
      wait_armed_q <= 1'b0;
      irq_set_q    <= 1'b0;
      in_rst_q     <= 1'b0;
      stall_q      <= 1'b0;
      x_q          <= '0;
      y_q          <= '0;
      osr_q        <= '0;
      ocnt_q       <= 6'd32;
      isr_q        <= '0;
      icnt_q       <= '0;
      pin_r_q      <= '0;
      pin_f_q      <= '0;
      pindir_q     <= '0;
      lane_r_q     <= '0;
      lane_f_q     <= '0;
      irqf_q       <= '0;
      rxw_v_q      <= 1'b0;
      rxw_pp_q     <= 1'b0;
      for (int k = 0; k < 3; k++) begin
        rx_lt[k] <= DEPTH > k;
      end
    end else begin
      rx_lt        <= f_rx_lt;
      fresh_q      <= xmode_next || !nx_cur_v;
      ppx_q        <= !xmode_next && !soft_rst && n_rxw_v && n_rxw_pp;
      xmode_e_q    <= xmode_next;
      forced_q     <= forced_d;
      cur_forced_q <= n_cur_forced;
      steps_q      <= n_steps;
      wait_armed_q <= n_wait_armed;
      irq_set_q    <= n_irq_set;
      x_q          <= n_x;
      y_q          <= n_y;
      isr_q        <= n_isr;
      icnt_q       <= n_icnt;
      osr_q        <= n_osr;
      ocnt_q       <= n_ocnt;
      pin_r_q      <= n_pin_r;
      pin_f_q      <= n_pin_f;
      pindir_q     <= n_pindir;
      irqf_q       <= (n_irqf & ~irqf_clr) | irqf_set;
      rxw_v_q      <= n_rxw_v;
      rxw_pp_q     <= n_rxw_pp;
      stall_q      <= (decide || xmode) ? (mode == psm_pkg::M_STALL) : stall_q;
      in_rst_q     <= decide ? n_in_rst : in_rst_q;
      if (soft_rst) begin
        pc_q         <= cfg.start[PCW-1:0];
        cur_v_q      <= 1'b0;
        cur_forced_q <= 1'b0;
        step_busy_q  <= 1'b0;
        kq           <= '0;
        jq           <= '0;
        pre_q        <= 1'b0;
        dly_q        <= '0;
        wait_q       <= 1'b1;
        osr_q        <= '0;
        ocnt_q       <= 6'd32;
        isr_q        <= '0;
        icnt_q       <= '0;
        lane_r_q     <= cfg.lane_idle;
        lane_f_q     <= cfg.lane_idle;
        if (n_rxw_pp) begin
          rxw_v_q <= 1'b0;
        end
        rxw_pp_q <= 1'b0;
        if (restart) begin
          in_rst_q <= 1'b0;
          stall_q  <= 1'b0;
        end
      end else begin
        pc_q        <= n_pc;
        cur_v_q     <= n_cur_v;
        step_busy_q <= n_step_busy;
        kq          <= n_k;
        jq          <= n_j;
        pre_q       <= n_pre;
        dly_q       <= n_dly;
        wait_q      <= n_wait;
        lane_r_q    <= n_lane_r;
        lane_f_q    <= n_lane_f;
      end
    end
  end

  // -- Receive and instruction registers --------------------------------------
  always_ff @(posedge clk) begin
    rxw_q <= n_rxw;
  end

  always_ff @(posedge clk) begin
    instr_q <= forced_d ? exec_word_next : ir_next;
  end

  assign flags_set = fl;
  assign irqf      = irqf_q;
  assign exec_busy = cur_forced_q;
  assign pc        = pc_q;
  assign stalled   = stall_q;
  assign dbg_x     = x_q;
  assign dbg_y     = y_q;
  assign dbg_osr   = cfg.out_left ? osr_q : psm_pkg::bitrev(osr_q);
  assign dbg_isr   = cfg.in_left ? isr_q : psm_pkg::bitrev(isr_q);
  assign dbg_ocnt  = ocnt_q;
  assign dbg_icnt  = icnt_q;
  assign dbg_steps = steps_q;

endmodule

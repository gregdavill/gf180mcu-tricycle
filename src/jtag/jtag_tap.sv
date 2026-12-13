// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module jtag_tap #(
  parameter logic [31:0] IDCODE = 32'h1000_1001
) (
  input  logic tck,
  input  logic tms,
  input  logic tdi,
  input  logic trst_n,
  output logic tdo,
  output logic tdo_oe,

  output logic wrck,
  output logic wrstn,
  output logic select_wir,
  output logic capture_wr,
  output logic shift_wr,
  output logic update_wr,
  output logic wsi,
  input  logic wso,

  output logic tck_sel,

  output logic [4:0] user_ir,
  output logic       user_capture_dr,
  output logic       user_shift_dr,
  output logic       user_update_dr,
  input  logic       user_sel,
  input  logic       user_tdo
);

  localparam int unsigned IR_W = 5;
  localparam logic [IR_W-1:0] I_IDCODE = 5'b00001;
  localparam logic [IR_W-1:0] I_MBIST_WIR = 5'b01000;
  localparam logic [IR_W-1:0] I_MBIST_WDR = 5'b01001;
  localparam logic [IR_W-1:0] I_MBIST_CLK = 5'b01010;
  /* verilator lint_off UNUSEDPARAM */
  localparam logic [IR_W-1:0] I_BYPASS = 5'b11111;
  /* verilator lint_on UNUSEDPARAM */

  // -- TAP state machine ------------------------------------------------------
  localparam logic [3:0] TLR = 4'h0, RTI = 4'h1, SEL_DR = 4'h2, CAP_DR = 4'h3, SH_DR = 4'h4,
      EX1_DR = 4'h5, PA_DR = 4'h6, EX2_DR = 4'h7, UP_DR = 4'h8, SEL_IR = 4'h9, CAP_IR = 4'hA,
      SH_IR = 4'hB, EX1_IR = 4'hC, PA_IR = 4'hD, EX2_IR = 4'hE, UP_IR = 4'hF;

  logic [3:0] st, nx;

  always_comb begin
    case (st)
      TLR:     nx = tms ? TLR : RTI;
      RTI:     nx = tms ? SEL_DR : RTI;
      SEL_DR:  nx = tms ? SEL_IR : CAP_DR;
      CAP_DR:  nx = tms ? EX1_DR : SH_DR;
      SH_DR:   nx = tms ? EX1_DR : SH_DR;
      EX1_DR:  nx = tms ? UP_DR : PA_DR;
      PA_DR:   nx = tms ? EX2_DR : PA_DR;
      EX2_DR:  nx = tms ? UP_DR : SH_DR;
      UP_DR:   nx = tms ? SEL_DR : RTI;
      SEL_IR:  nx = tms ? TLR : CAP_IR;
      CAP_IR:  nx = tms ? EX1_IR : SH_IR;
      SH_IR:   nx = tms ? EX1_IR : SH_IR;
      EX1_IR:  nx = tms ? UP_IR : PA_IR;
      PA_IR:   nx = tms ? EX2_IR : PA_IR;
      EX2_IR:  nx = tms ? UP_IR : SH_IR;
      UP_IR:   nx = tms ? SEL_DR : RTI;
      default: nx = TLR;
    endcase
  end

  always_ff @(posedge tck or negedge trst_n) begin
    if (!trst_n) begin
      st <= TLR;
    end else begin
      st <= nx;
    end
  end

  // -- Instruction register ---------------------------------------------------
  logic [IR_W-1:0] ir_sr, ir;

  always_ff @(posedge tck or negedge trst_n) begin
    if (!trst_n) begin
      ir_sr <= '0;
    end else if (st == CAP_IR) begin
      ir_sr <= {{(IR_W - 2) {1'b0}}, 2'b01};
    end else if (st == SH_IR) begin
      ir_sr <= {tdi, ir_sr[IR_W-1:1]};
    end
  end

  always_ff @(negedge tck or negedge trst_n) begin
    if (!trst_n) begin
      ir <= I_IDCODE;
    end else if (st == TLR) begin
      ir <= I_IDCODE;
    end else if (st == UP_IR) begin
      ir <= ir_sr;
    end
  end

  // -- Data register capture and shift ----------------------------------------
  logic [31:0] id_sr;
  logic byp;
  logic clk_sr;
  logic is_1500;

  assign is_1500 = (ir == I_MBIST_WIR) || (ir == I_MBIST_WDR);

  always_ff @(posedge tck) begin
    if (st == CAP_DR) begin
      id_sr  <= IDCODE;
      byp    <= 1'b0;
      clk_sr <= tck_sel;
    end else if (st == SH_DR) begin
      id_sr  <= {tdi, id_sr[31:1]};
      byp    <= tdi;
      clk_sr <= tdi;
    end
  end

  always_ff @(negedge tck or negedge trst_n) begin
    if (!trst_n) begin
      tck_sel <= 1'b0;
    end else if (st == TLR) begin
      tck_sel <= 1'b0;
    end else if (st == UP_DR && ir == I_MBIST_CLK) begin
      tck_sel <= clk_sr;
    end
  end

  // -- Wrapper interface ------------------------------------------------------
  assign user_ir         = ir;
  assign user_capture_dr = (st == CAP_DR);
  assign user_shift_dr   = (st == SH_DR);
  assign user_update_dr  = (st == UP_DR);

  assign wrck            = tck;
  assign wsi             = tdi;
  assign select_wir      = (ir == I_MBIST_WIR);
  assign capture_wr      = is_1500 && (st == CAP_DR);
  assign shift_wr        = is_1500 && (st == SH_DR);
  assign update_wr       = is_1500 && (st == UP_DR);

  always_ff @(negedge tck or negedge trst_n) begin
    if (!trst_n) begin
      wrstn <= 1'b0;
    end else begin
      wrstn <= (st != TLR);
    end
  end

  // -- TDO output -------------------------------------------------------------
  always_ff @(negedge tck or negedge trst_n) begin
    if (!trst_n) begin
      tdo    <= 1'b0;
      tdo_oe <= 1'b0;
    end else begin
      tdo_oe <= (st == SH_IR) || (st == SH_DR);
      if (st == SH_IR) begin
        tdo <= ir_sr[0];
      end else if (ir == I_IDCODE) begin
        tdo <= id_sr[0];
      end else if (is_1500) begin
        tdo <= wso;
      end else if (ir == I_MBIST_CLK) begin
        tdo <= clk_sr;
      end else if (user_sel) begin
        tdo <= user_tdo;
      end else begin
        tdo <= byp;
      end
    end
  end

endmodule

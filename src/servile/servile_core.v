/*
 * servile_core.v : SERV core with its register file in a shared byte-wide
 * SRAM. Based on subservient_core.v from subservient (Olof Kindgren,
 * Apache-2.0).
 *
 * Local memory map (o_wb_ext gets every address with [31:30] != 0, data
 * accesses and instruction fetches):
 *   0x0000_0000-0x3fff_ffff  SRAM, aliased every 512 B; registers in the
 *                            top 128 B (144 B with WITH_CSR)
 *
 * SPDX-FileCopyrightText: 2021 Olof Kindgren <olof.kindgren@gmail.com>
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none
module servile_core
  #(//Memory parameters
    parameter memsize = 512,
    parameter RESET_STRATEGY = "MINI",
    parameter WITH_CSR = 1,
    parameter WITH_C = 0,
    parameter RESET_PC = 32'h00000000,
    parameter [3:0] HARTID = 4'd0,
    parameter aw    = $clog2(memsize))
  (
   input wire 		i_clk,
   input wire 		i_rst,
   input wire 		i_timer_irq,

   //SRAM interface
   output wire [aw-1:0] o_sram_waddr,
   output wire [7:0] 	o_sram_wdata,
   output wire 		o_sram_wen,
   output wire [aw-1:0] o_sram_raddr,
   input wire [7:0] 	i_sram_rdata,
   output wire 		o_sram_ren,

   //Periperal interface
   output wire [31:0] 	o_wb_adr,
   output wire [31:0] 	o_wb_dat,
   output wire [3:0] 	o_wb_sel,
   output wire 		o_wb_we ,
   output wire 		o_wb_stb,
   output wire 		o_wb_ifetch, // the access is an instruction fetch
   input wire 		i_wb_ack,
   input wire [31:0] 	i_wb_rdt,    // a fetch's word, with i_wb_ack
   input wire 		i_wb_err, // in place of the ack: access-fault trap
   //Serial data (sbus_master): shift the data buffer, o_wb_dat[0] out
   input wire 		i_wb_sh,
   input wire 		i_wb_sd,

   //Debug (src/servile/servile_dbg.sv)
   input wire 		i_dbg_rst,
   input wire 		i_dbg_x0real, // x0 reads its SRAM slot (debug goto)
   input wire 		i_dbg_haltreq,
   input wire 		i_dbg_resumereq,
   input wire 		i_dbg_resethaltreq,
   output wire 		o_dbg_halted,
   output wire 		o_dbg_hold,
   output wire [31:0] 	o_dbg_pc,
   input wire 		i_dbg_exec,
   input wire [31:0] 	i_dbg_inj_rdt,
   output wire 		o_dbg_inj_beat2,
   input wire 		i_dbg_csr_req,
   input wire 		i_dbg_csr_we,
   input wire [3:0] 	i_dbg_csr_addr,
   input wire [4:0] 	i_dbg_csr_pos,
   input wire 		i_dbg_csr_wbit,
   output wire 		o_dbg_csr_rbit);

   localparam regs = 32+WITH_CSR*4;

   localparam rf_width = 8;

   wire [31:0] 	wb_mem_adr;
   wire [31:0] 	wb_mem_dat;
   wire [3:0] 	wb_mem_sel;
   wire 	wb_mem_we;
   wire 	wb_mem_stb;
   wire [31:0] 	wb_mem_rdt;
   wire 	wb_mem_ack;

   wire [6+WITH_CSR:0] rf_waddr;
   wire [rf_width-1:0] rf_wdata;
   wire 	       rf_wen;
   wire [6+WITH_CSR:0] rf_raddr;
   wire [rf_width-1:0] rf_rdata;
   wire 	       rf_ren;

   servile_rf_mem_if
     #(.depth   (memsize),
       .rf_regs (regs))
   rf_mem_if
     (// Wishbone interface
      .i_clk (i_clk),
      .i_rst (i_rst),

      .i_waddr  (rf_waddr),
      .i_wdata  (rf_wdata),
      .i_wen    (rf_wen),
      .i_raddr  (rf_raddr),
      .o_rdata  (rf_rdata),
      .i_ren    (rf_ren),
      .i_x0real (i_dbg_x0real),

      .o_sram_waddr (o_sram_waddr),
      .o_sram_wdata (o_sram_wdata),
      .o_sram_wen   (o_sram_wen),
      .o_sram_raddr (o_sram_raddr),
      .i_sram_rdata (i_sram_rdata),
      .o_sram_ren   (o_sram_ren),

      .i_wb_adr (wb_mem_adr[$clog2(memsize)-1:2]),
      .i_wb_stb (wb_mem_stb),
      .i_wb_we  (wb_mem_we) ,
      .i_wb_sel (wb_mem_sel),
      .i_wb_dat (wb_mem_dat),
      .o_wb_rdt (wb_mem_rdt),
      .o_wb_ack (wb_mem_ack));

   servile
     #(.reset_strategy (RESET_STRATEGY),
       .reset_pc (RESET_PC),
       .hartid   (HARTID),
       .rf_width (rf_width),
       .with_c   (WITH_C),
       .with_csr (WITH_CSR))
   servile
     (
      .i_clk       (i_clk),
      .i_rst       (i_rst),
      .i_timer_irq (i_timer_irq),
      //Memory interface
      .o_wb_mem_adr   (wb_mem_adr),
      .o_wb_mem_dat   (wb_mem_dat),
      .o_wb_mem_sel   (wb_mem_sel),
      .o_wb_mem_we    (wb_mem_we),
      .o_wb_mem_stb   (wb_mem_stb),
      .i_wb_mem_rdt   (wb_mem_rdt),
      .i_wb_mem_ack   (wb_mem_ack),

      //Extension interface
      .o_wb_ext_adr   (o_wb_adr),
      .o_wb_ext_dat   (o_wb_dat),
      .o_wb_ext_sel   (o_wb_sel),
      .o_wb_ext_we    (o_wb_we),
      .o_wb_ext_stb   (o_wb_stb),
      .o_wb_ext_ifetch(o_wb_ifetch),
      .i_wb_ext_ack   (i_wb_ack),
      .i_wb_ext_rdt   (i_wb_rdt),
      .i_wb_ext_sh    (i_wb_sh),
      .i_wb_ext_sd    (i_wb_sd),
      .i_wb_ext_err   (i_wb_err),

      //RF IF
      .o_rf_waddr  (rf_waddr),
      .o_rf_wdata  (rf_wdata),
      .o_rf_wen    (rf_wen),
      .o_rf_raddr  (rf_raddr),
      .o_rf_ren    (rf_ren),
      .i_rf_rdata  (rf_rdata),

      .i_dbg_rst          (i_dbg_rst),
      .i_dbg_haltreq      (i_dbg_haltreq),
      .i_dbg_resumereq    (i_dbg_resumereq),
      .i_dbg_resethaltreq (i_dbg_resethaltreq),
      .o_dbg_halted       (o_dbg_halted),
      .o_dbg_hold         (o_dbg_hold),
      .o_dbg_pc           (o_dbg_pc),
      .i_dbg_exec         (i_dbg_exec),
      .i_dbg_inj_rdt      (i_dbg_inj_rdt),
      .o_dbg_inj_beat2    (o_dbg_inj_beat2),
      .i_dbg_csr_req      (i_dbg_csr_req),
      .i_dbg_csr_we       (i_dbg_csr_we),
      .i_dbg_csr_addr     (i_dbg_csr_addr),
      .i_dbg_csr_pos      (i_dbg_csr_pos),
      .i_dbg_csr_wbit     (i_dbg_csr_wbit),
      .o_dbg_csr_rbit     (o_dbg_csr_rbit));

endmodule

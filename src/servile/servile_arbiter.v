/*
 * servile_arbiter.v : I/D arbiter for the servile convenience wrapper.
 *  Relies on the fact that not ibus and dbus are active at the same time.
 *  Forked: acks are routed by a flop (see ifetch); the arbiter sits in
 *  front of servile_mux, so instruction fetches reach the external port
 *  too (o_wb_mem_ifetch marks them; sel reads 4'hf), and a bus error
 *  (i_wb_mem_err, in place of the ack) is routed to the bus that caused it.
 *
 * SPDX-FileCopyrightText: 2024 Olof Kindgren <olof.kindgren@gmail.com>
 * SPDX-License-Identifier: Apache-2.0
 */

module servile_arbiter
  (
   input wire 	      i_clk,
   input wire 	      i_rst,
   input wire [31:0]  i_wb_cpu_dbus_adr,
   input wire [31:0]  i_wb_cpu_dbus_dat,
   input wire [3:0]   i_wb_cpu_dbus_sel,
   input wire 	      i_wb_cpu_dbus_we,
   input wire 	      i_wb_cpu_dbus_stb,
   output wire [31:0] o_wb_cpu_dbus_rdt,
   output wire 	      o_wb_cpu_dbus_ack,
   output wire 	      o_wb_cpu_dbus_err,

   input wire [31:0]  i_wb_cpu_ibus_adr,
   input wire 	      i_wb_cpu_ibus_stb,
   output wire [31:0] o_wb_cpu_ibus_rdt,
   output wire 	      o_wb_cpu_ibus_ack,
   output wire 	      o_wb_cpu_ibus_err,

   output wire [31:0] o_wb_mem_adr,
   output wire [31:0] o_wb_mem_dat,
   output wire [3:0]  o_wb_mem_sel,
   output wire 	      o_wb_mem_we,
   output wire 	      o_wb_mem_stb,
   output wire 	      o_wb_mem_ifetch,
   input wire [31:0]  i_wb_mem_rdt,
   input wire 	      i_wb_mem_ack,
   input wire 	      i_wb_mem_err);

   assign o_wb_cpu_dbus_rdt = i_wb_mem_rdt;
   // Acks are routed by a flop recording that the access in flight is a
   // fetch (acks are registered, so it is set by then), not by the
   // request: keeps the request out of the ack path
   reg 		      ifetch;
   wire 	      done = i_wb_mem_ack | i_wb_mem_err;
   always @(posedge i_clk) begin
      if (done) ifetch <= 1'b0;
      else if (i_wb_cpu_ibus_stb) ifetch <= 1'b1;
      if (i_rst) ifetch <= 1'b0;
   end

   assign o_wb_cpu_dbus_ack = i_wb_mem_ack & !ifetch;
   assign o_wb_cpu_dbus_err = i_wb_mem_err & !ifetch;

   // A fetch error acks the fetch, with the error flag
   assign o_wb_cpu_ibus_rdt = i_wb_mem_rdt;
   assign o_wb_cpu_ibus_ack = done & ifetch;
   assign o_wb_cpu_ibus_err = i_wb_mem_err & ifetch;

   assign o_wb_mem_adr = i_wb_cpu_ibus_stb ? i_wb_cpu_ibus_adr : i_wb_cpu_dbus_adr;
   assign o_wb_mem_dat = i_wb_cpu_dbus_dat;
   assign o_wb_mem_sel = i_wb_cpu_dbus_sel | {4{i_wb_cpu_ibus_stb}};
   assign o_wb_mem_we  = i_wb_cpu_dbus_we & !i_wb_cpu_ibus_stb;
   assign o_wb_mem_stb = i_wb_cpu_ibus_stb | i_wb_cpu_dbus_stb;
   assign o_wb_mem_ifetch = i_wb_cpu_ibus_stb;

`ifndef SYNTHESIS
   // SERV never fetches while a data access is pending (and the reverse)
   always @(posedge i_clk)
     if (!i_rst & i_wb_cpu_ibus_stb & i_wb_cpu_dbus_stb)
       $error("servile_arbiter: ibus and dbus requests overlap");
`endif

endmodule

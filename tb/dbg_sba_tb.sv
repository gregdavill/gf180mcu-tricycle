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
  logic [   3:0] sel;
  logic [AW+1:0] adr;
  logic [   4:0] bidx;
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
  int          w;
  always_ff @(posedge clk) if (wbeat) wd[bidx] <= d;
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
          if (we) for (int b = 0; b < 4; b++) if (sel[b]) mem[adr[9:2]][8*b+:8] <= wd[8*b+:8];
        end else w <= w + 1;
      end
    end
  end
endmodule

module dbg_sba_tb;
  logic clk = 0, rst_n = 0, sys_rst_n = 1;
  always #10 clk = ~clk;

  logic m_req[2], m_mem[2], m_gnt[2], m_err[2], m_tx_vld[2], m_tx[2], m_rx_vld[2], m_rx[2];
  logic [3:0] m_idx[2];
  logic s_rx_vld[32], s_rx[32], s_tx_vld[32], s_tx[32], s_dbg[32];
  localparam logic [31:0] PRESENT = 32'h0001_002A;

  sbus_xbar #(
    .N      (2),
    .PRESENT(PRESENT),
    .DBG    (32'h2)
  ) u_xbar (
    .clk     (clk),
    .rst_n   (sys_rst_n && rst_n),
    .m_req   (m_req),
    .m_idx   (m_idx),
    .m_mem   (m_mem),
    .m_gnt   (m_gnt),
    .m_err   (m_err),
    .m_tx_vld(m_tx_vld),
    .m_tx    (m_tx),
    .m_rx_vld(m_rx_vld),
    .m_rx    (m_rx),
    .s_rx_vld(s_rx_vld),
    .s_rx    (s_rx),
    .s_tx_vld(s_tx_vld),
    .s_tx    (s_tx),
    .s_dbg   (s_dbg)
  );
  for (genvar k = 0; k < 32; k++) begin : g_off
    if (!PRESENT[k]) begin : g
      assign s_tx_vld[k] = 0;
      assign s_tx[k]     = 0;
    end
  end

  wire brst = sys_rst_n && rst_n;
  logic dbg1, dbg3, dbg16, dbg5;
  tb_smem #(
    .AW(10)
  ) u_r1 (
    .clk     (clk),
    .rst_n   (brst),
    .rx_vld  (s_rx_vld[1]),
    .rx      (s_rx[1]),
    .tx_vld  (s_tx_vld[1]),
    .tx      (s_tx[1]),
    .dbg     (s_dbg[1]),
    .dbg_seen(dbg1)
  );
  tb_smem #(
    .AW(22)
  ) u_m16 (
    .clk     (clk),
    .rst_n   (brst),
    .rx_vld  (s_rx_vld[16]),
    .rx      (s_rx[16]),
    .tx_vld  (s_tx_vld[16]),
    .tx      (s_tx[16]),
    .dbg     (s_dbg[16]),
    .dbg_seen(dbg16)
  );
  tb_smem #(
    .AW  (10),
    .WAIT(300)
  ) u_r3 (
    .clk     (clk),
    .rst_n   (brst),
    .rx_vld  (s_rx_vld[3]),
    .rx      (s_rx[3]),
    .tx_vld  (s_tx_vld[3]),
    .tx      (s_tx[3]),
    .dbg     (s_dbg[3]),
    .dbg_seen(dbg3)
  );
  tb_smem #(
    .AW (10),
    .ERR(1)
  ) u_r5 (
    .clk     (clk),
    .rst_n   (brst),
    .rx_vld  (s_rx_vld[5]),
    .rx      (s_rx[5]),
    .tx_vld  (s_tx_vld[5]),
    .tx      (s_tx[5]),
    .dbg     (s_dbg[5]),
    .dbg_seen(dbg5)
  );

  logic [31:0] c_adr, c_buf;
  logic [3:0] c_sel;
  logic c_we, c_stb = 0, c_ack, c_err, c_sh, c_sd, c_loc, c_idle;
  sbus_master u_core (
    .clk   (clk),
    .rst_n (brst),
    .wb_adr(c_adr),
    .wb_sel(c_sel),
    .wb_we (c_we),
    .wb_stb(c_stb),
    .ifetch(1'b0),
    .wb_ack(c_ack),
    .rdt   (),
    .idle  (c_idle),
    .wb_err(c_err),
    .sh    (c_sh),
    .sd    (c_sd),
    .sq    (c_buf[0]),
    .req   (m_req[0]),
    .idx   (m_idx[0]),
    .mem   (m_mem[0]),
    .loc   (c_loc),
    .gnt   (m_gnt[0]),
    .err   (m_err[0]),
    .tx_vld(m_tx_vld[0]),
    .tx    (m_tx[0]),
    .rx_vld(m_rx_vld[0]),
    .rx    (m_rx[0])
  );
  always @(posedge clk) if (c_sh) c_buf <= {c_sd, c_buf[31:1]};

  task automatic core_acc(input bit w, input logic [31:0] a, input logic [31:0] dat,
                          output logic [31:0] r);
    @(negedge clk);
    c_adr = a;
    c_sel = 4'hF;
    c_we  = w;
    c_buf = dat;
    c_stb = 1;
    do @(posedge clk); while (!c_ack && !c_err);
    @(negedge clk);
    c_stb = 0;
    r     = c_buf;
  endtask

  bit core_on = 0;
  int core_n = 0;
  int errors = 0;
  initial begin
    logic [31:0] r, v;
    logic [31:0] a;
    wait (core_on);
    while (core_on) begin
      a = ($urandom & 1) ? 32'h8000_0200 : 32'h4000_1200;
      a = a + (($urandom % 128) << 2);
      v = $urandom;
      core_acc(1, a, v, r);
      core_acc(0, a, 0, r);
      if (r !== v) begin
        errors++;
        $display("ERROR %0t: core read %h = %h, expected %h", $time, a, r, v);
      end
      core_n++;
    end
  end

  logic req_tgl = 0, ack_tgl;
  logic [6:0] req_addr;
  logic [31:0] req_data, rsp_data;
  logic [ 1:0] req_op;
  logic        ndmreset;
  logic [31:0] hart_pc  [1];
  logic [ 7:0] cm_rdat  [1];
  assign hart_pc[0] = 0;
  assign cm_rdat[0] = 0;

  dbg_dm #(
    .NUM_HARTS(1)
  ) dut (
    .clk              (clk),
    .rst_n            (rst_n),
    .req_tgl          (req_tgl),
    .req_addr         (req_addr),
    .req_data         (req_data),
    .req_op           (req_op),
    .ack_tgl          (ack_tgl),
    .rsp_data         (rsp_data),
    .ndmreset         (ndmreset),
    .sys_rst_n        (sys_rst_n),
    .hart_dbg_rst     (),
    .hart_reset       (),
    .hart_haltreq     (),
    .hart_resumereq   (),
    .hart_resethaltreq(),
    .hart_halted      (1'b0),
    .hart_in_reset    (1'b0),
    .hart_pc          (hart_pc),
    .hart_exec        (),
    .hart_x0real      (),
    .inj_rdt          (),
    .hart_inj_beat2   (1'b0),
    .hart_csr_req     (),
    .hart_csr_we      (),
    .hart_csr_addr    (),
    .hart_csr_pos     (),
    .hart_csr_wbit    (),
    .hart_csr_rbit    (1'b0),
    .cm_req           (),
    .cm_sel           (),
    .cm_we            (),
    .cm_adr           (),
    .cm_wdat          (),
    .cm_rdat          (cm_rdat),
    .sb_req           (m_req[1]),
    .sb_idx           (m_idx[1]),
    .sb_mem           (m_mem[1]),
    .sb_gnt           (m_gnt[1]),
    .sb_err           (m_err[1]),
    .sb_tx_vld        (m_tx_vld[1]),
    .sb_tx            (m_tx[1]),
    .sb_rx_vld        (m_rx_vld[1]),
    .sb_rx            (m_rx[1])
  );

  localparam logic [6:0] DMCONTROL = 7'h10, SBCS = 7'h38, SBADDR = 7'h39, SBDATA = 7'h3C;
  localparam int RONADDR = 1 << 20, AUTOINC = 1 << 16, RONDATA = 1 << 15;
  localparam int BUSYERR = 1 << 22, ERRCLR = 7 << 12;
  function automatic int acc(input int sz);
    return sz << 17;
  endfunction

  task automatic dmi(input logic [6:0] a, input logic [31:0] d, input logic [1:0] op,
                     output logic [31:0] r);
    @(negedge clk);
    req_addr = a;
    req_data = d;
    req_op   = op;
    req_tgl  = ~req_tgl;
    while (ack_tgl !== req_tgl) @(negedge clk);
    r = rsp_data;
    repeat (4) @(negedge clk);
  endtask
  task automatic dwr(input logic [6:0] a, input logic [31:0] d);
    logic [31:0] r;
    dmi(a, d, 2'd2, r);
  endtask
  task automatic drd(input logic [6:0] a, output logic [31:0] r);
    dmi(a, 0, 2'd1, r);
  endtask

  task automatic check(input string what, input logic [31:0] got, input logic [31:0] exp);
    if (got !== exp) begin
      errors++;
      $display("ERROR %0t: %s = %h, expected %h", $time, what, got, exp);
    end
  endtask

  task automatic wait_idle(output logic [31:0] cs);
    int n = 0;
    do begin
      drd(SBCS, cs);
      n++;
    end while (cs[21] && n < 1000);
    if (cs[21]) begin
      errors++;
      $display("ERROR %0t: sbbusy stuck", $time);
    end
  endtask

  task automatic sb_write(input logic [31:0] a, input logic [31:0] d, input int sz);
    logic [31:0] cs;
    dwr(SBCS, acc(sz));
    dwr(SBADDR, a);
    dwr(SBDATA, d);
    wait_idle(cs);
    check($sformatf("write %h sberror", a), cs[14:12], 0);
  endtask

  task automatic sb_read(input logic [31:0] a, input int sz, output logic [31:0] r);
    logic [31:0] cs;
    dwr(SBCS, acc(sz) | RONADDR);
    dwr(SBADDR, a);
    wait_idle(cs);
    check($sformatf("read %h sberror", a), cs[14:12], 0);
    drd(SBDATA, r);
  endtask

  task automatic sb_fail(input bit w, input logic [31:0] a, input int sz, input int e);
    logic [31:0] cs;
    dwr(SBCS, acc(sz) | (w ? 0 : RONADDR));
    dwr(SBADDR, a);
    if (w) dwr(SBDATA, 32'h5555_5555);
    wait_idle(cs);
    check($sformatf("%s %h sberror", w ? "write" : "read", a), cs[14:12], 32'(e));
    dwr(SBADDR, 32'h4000_1000);
    drd(SBCS, cs);
    check("no access with sberror set", cs[21], 0);
    dwr(SBCS, acc(2) | ERRCLR);
    drd(SBCS, cs);
    check("sberror cleared", cs[14:12], 0);
  endtask

  logic [31:0] r, cs, exp;
  int n0;

  initial begin
    repeat (3) @(posedge clk);
    rst_n = 1;
    repeat (3) @(posedge clk);
    dwr(DMCONTROL, 0);
    dwr(DMCONTROL, 1);

    drd(SBCS, r);
    check("sbcs reset", r, 32'h2004_0407);
    dwr(SBADDR, 32'h1234_5678);
    drd(SBADDR, r);
    check("sbaddress0", r, 32'h1234_5678);
    dwr(SBCS, acc(2));
    drd(SBDATA, r);
    check("sbdata0 reset", r, 0);
    drd(SBCS, r);
    check("sbdata0 read: no access", r, 32'h2004_0407);

    core_on = 1;

    sb_write(32'h4000_1010, 32'h1122_3344, 2);
    check("mem 32-bit write", u_r1.mem[4], 32'h1122_3344);
    check("s_dbg on the debugger's frame", dbg1, 1);
    u_r1.mem[5] = 32'hCAFE_F00D;
    sb_read(32'h4000_1014, 2, r);
    check("32-bit read", r, 32'hCAFE_F00D);

    for (int b = 0; b < 4; b++) begin
      u_r1.mem[6] = 32'h0;
      sb_write(32'h4000_1018 + b, 32'h1234_56A0 + b, 0);
      check($sformatf("8-bit write lane %0d", b), u_r1.mem[6], (32'hA0 + b) << (8 * b));
      u_r1.mem[7] = 32'h4433_2211;
      sb_read(32'h4000_101C + b, 0, r);
      check($sformatf("8-bit read lane %0d", b), r[7:0], 8'h11 * (b + 1));
    end
    for (int h = 0; h < 2; h++) begin
      u_r1.mem[6] = 32'h0;
      sb_write(32'h4000_1018 + 2 * h, 32'h1234_BEE0 + h, 1);
      check($sformatf("16-bit write lane %0d", h), u_r1.mem[6], (32'hBEE0 + h) << (16 * h));
      sb_read(32'h4000_101C + 2 * h, 1, r);
      check($sformatf("16-bit read lane %0d", h), r[15:0], h ? 16'h4433 : 16'h2211);
    end

    dwr(SBCS, acc(2) | AUTOINC);
    dwr(SBADDR, 32'h4000_1040);
    for (int k = 0; k < 8; k++) begin
      dwr(SBDATA, 32'hB10C_0000 + k);
      wait_idle(cs);
    end
    drd(SBADDR, r);
    check("sbaddress0 after 8 autoincrement writes", r, 32'h4000_1060);
    for (int k = 0; k < 8; k++) check("block write", u_r1.mem[16+k], 32'hB10C_0000 + k);
    dwr(SBCS, acc(2) | AUTOINC | RONADDR | RONDATA);
    dwr(SBADDR, 32'h4000_1040);
    for (int k = 0; k < 8; k++) begin
      wait_idle(cs);
      if (k == 7) dwr(SBCS, acc(2) | AUTOINC);
      drd(SBDATA, r);
      check($sformatf("block read %0d", k), r, 32'hB10C_0000 + k);
    end
    drd(SBADDR, r);
    check("sbaddress0 after 8 autoincrement reads", r, 32'h4000_1060);
    dwr(SBCS, acc(0) | AUTOINC | RONADDR | RONDATA);
    dwr(SBADDR, 32'h4000_1040);
    for (int k = 0; k < 6; k++) begin
      wait_idle(cs);
      drd(SBDATA, r);
      exp = 32'hB10C_0000 + k / 4;
      check($sformatf("byte block read %0d", k), r[7:0], exp[8*(k%4)+:8]);
    end
    wait_idle(cs);
    dwr(SBCS, acc(2));

    sb_write(32'h8000_0044, 32'hFEED_BEEF, 2);
    check("memory window write", u_m16.mem[17], 32'hFEED_BEEF);
    sb_write(32'h8000_0047, 32'h0000_0012, 0);
    check("memory window byte write", u_m16.mem[17], 32'h12ED_BEEF);
    sb_read(32'h8000_0046, 1, r);
    check("memory window 16-bit read", r[15:0], 16'h12ED);

    sb_fail(0, 32'h4000_C000, 2, 2);
    sb_fail(1, 32'h4000_C000, 2, 2);
    sb_fail(0, 32'h4001_0000, 2, 2);
    sb_fail(0, 32'hC000_0000, 2, 2);
    sb_fail(1, 32'h0000_0100, 2, 2);
    sb_fail(0, 32'h4000_1002, 2, 3);
    sb_fail(1, 32'h4000_1001, 1, 3);
    sb_fail(0, 32'h4000_1000, 3, 4);
    sb_fail(0, 32'h4000_5000, 2, 7);
    sb_fail(1, 32'h4000_5000, 2, 7);

    u_r3.mem[0] = 32'h5EED_0000;
    dwr(SBCS, acc(2) | RONADDR);
    dwr(SBADDR, 32'h4000_3000);
    drd(SBCS, cs);
    check("sbbusy", cs[22:21], 2'b01);
    drd(SBADDR, r);
    check("sbaddress0 while busy", r, 32'h4000_3000);
    dwr(SBADDR, 32'h4000_1000);
    drd(SBCS, cs);
    check("sbbusyerror (sbaddress0 write)", cs[22:21], 2'b11);
    drd(SBADDR, r);
    check("sbaddress0 kept", r, 32'h4000_3000);
    wait_idle(cs);
    check("sbbusyerror kept", cs[22], 1);
    dwr(SBCS, acc(2) | BUSYERR);
    drd(SBCS, cs);
    check("sbbusyerror cleared", cs[22], 0);
    drd(SBDATA, r);
    check("slow read", r, 32'h5EED_0000);
    check("s_dbg, slow target", dbg3, 1);
    dwr(SBCS, acc(2));
    dwr(SBDATA, 32'h0BAD_0BAD);
    dwr(SBDATA, 32'h1111_1111);
    drd(SBDATA, r);
    drd(SBCS, cs);
    check("sbbusyerror (sbdata0 write, read)", cs[22:21], 2'b11);
    dwr(SBADDR, 32'h4000_3004);
    dwr(SBCS, acc(2) | BUSYERR);
    dwr(SBDATA, 32'h2222_2222);
    wait_idle(cs);
    check("slow write", u_r3.mem[0], 32'h0BAD_0BAD);
    check("busy: no access started", cs[22], 1);
    dwr(SBCS, acc(2) | BUSYERR);
    dwr(SBDATA, 32'h3333_3333);
    wait_idle(cs);
    check("write after busyerror cleared", u_r3.mem[0], 32'h3333_3333);

    wait (u_r1.u_port.stb && !u_xbar.own[1][1]);
    @(posedge clk);
    @(posedge clk);
    @(posedge clk);
    check("s_dbg on a core's frame", dbg1, 0);

    dwr(SBCS, acc(2) | RONADDR);
    dwr(SBADDR, 32'h4000_3000);
    repeat (50) @(posedge clk);
    core_on = 0;
    wait (c_idle);
    sys_rst_n = 0;
    wait_idle(cs);
    check("bus reset mid access: sberror 7", cs[14:12], 7);
    dwr(SBCS, acc(2) | ERRCLR | RONADDR);
    dwr(SBADDR, 32'h4000_1010);
    wait_idle(cs);
    check("access while the bus is in reset: sberror 7", cs[14:12], 7);
    sys_rst_n = 1;
    dwr(SBCS, acc(2) | ERRCLR);
    sb_read(32'h4000_1010, 2, r);
    check("after the bus reset", r, 32'h1122_3344);

    dwr(SBCS, acc(0) | AUTOINC);
    dwr(DMCONTROL, 0);
    dwr(DMCONTROL, 1);
    drd(SBCS, r);
    check("sbcs after dmactive 0", r, 32'h2004_0407);
    drd(SBADDR, r);
    check("sbaddress0 after dmactive 0", r, 0);

    $display("core accesses alongside: %0d", core_n);
    if (core_n < 20) begin
      errors++;
      $display("ERROR: too few core accesses");
    end
    if (errors == 0) $display("PASS");
    else $display("FAIL: %0d errors", errors);
    $finish;
  end

  initial begin
    #20ms;
    $display("FAIL: timeout");
    $finish;
  end

endmodule

`default_nettype wire

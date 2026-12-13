// SPDX-FileCopyrightText: © 2026 XXX Authors
// SPDX-License-Identifier: Apache-2.0

// Per-hart RISC-V debug support (Sdext, Sdtrig; RISC-V Debug
// Specification 1.0) for SERV, outside the core, on the instruction fetch
// path (serv_top's memory-side ibus, after serv_aligner), plus the debug
// and trigger CSRs. The debug module (src/debug/dbg_dm.sv) does
// everything else: registers and SRAM through the SRAM byte port, the rest
// by having the hart execute instructions it injects here.
//
//  - Halt: the first fetch of an instruction is not issued; SERV waits
//    with the PC on the fetch address (o_pc), nothing in the core changes.
//    A fetch already sent always completes (the byte-wide SRAM interface
//    must not be cut off mid word).
//  - ebreak / c.ebreak with dcsr.ebreakm: the fetch completes but is not
//    passed on. A 32-bit ebreak at an address with bit 1 set (split over
//    two words) is not detected and traps normally; GDB uses c.ebreak there.
//  - Two mcontrol6 (type 6) triggers: execute address match (match 0,
//    select 0, size 0) in M-mode, timing "before" (hit0). action 1 enters
//    Debug Mode (only with dmode 1); action 0 raises a breakpoint
//    exception: o_bkpt makes serv_top replace the instruction with ebreak
//    (mcause 3, mepc = its pc), only while tcontrol.mte is 1. tcontrol:
//    a trap (not in Debug Mode) copies mte to mpte and clears mte, mret
//    copies mpte back. tdata2 holds 32 bits; the pc never has bit 0 set.
//  - Step: one instruction, then halt at the next fetch. Interrupts are
//    masked while stepping (dcsr.stepie = 0) and in Debug Mode (o_hold).
//  - Exec (debug module): while halted, give the waiting fetch the word on
//    i_inj_rdt (two half-word beats if pc[1] is set, as the aligner
//    expects; the debug module formats them using o_inj_beat2), let the
//    hart execute it, and halt again at its next fetch. dpc writes (jal)
//    and the program buffer use this. Its data accesses go to memory as
//    usual.
//
// Debug CSRs are bit serial, LSB first, one bit per cycle at position
// pos: from the hart's csr instructions (i_hcsr_*, SERV's counter, written
// with every access as SERV does: csrr writes back what it read) or from
// the debug module (i_csr_*, abstract commands, while halted). One read
// bit, one write bit. Index {addr[4], addr[2:0]}: 0 tselect, 1 tdata1,
// 2 tdata2, 4 tinfo, 5 tcontrol, 8 dcsr, 9 dpc (the hart reads 0: dpc is
// UNSPECIFIED in the program buffer; the debug module accesses it itself).
// tdata2 rotates through its LSB on every access. Fields are written as
// their bit goes past; a tdata1 value this trigger does not support (any
// unsupported bit seen up to bit 31) leaves it disabled at bit 31.

`default_nettype none

module servile_dbg (
    input wire i_clk,
    input wire i_rst,      // core reset (active high, synchronous)
    input wire i_dbg_rst,  // debug configuration reset (active high)

    // serv_top instruction bus (memory side of the aligner)
    input  wire [31:0] i_cpu_ibus_adr,
    input  wire        i_cpu_ibus_cyc,
    output wire [31:0] o_cpu_ibus_rdt,
    output wire        o_cpu_ibus_ack,
    output wire        o_cpu_ibus_err,  // fetch bus error, with the ack

    // To the I/D arbiter
    output wire [31:0] o_ibus_adr,
    output wire        o_ibus_stb,
    input  wire [31:0] i_ibus_rdt,
    input  wire        i_ibus_ack,
    input  wire        i_ibus_err,

    // serv_top
    output wire        o_dmode,         // Debug Mode (halted / injected)
    output reg         o_bkpt,          // the next instruction becomes ebreak
    input  wire        i_trap,          // pulse: a trap is taken
    input  wire        i_mret,          // pulse: mret
    input  wire        i_hcsr_en,       // csr instruction on a debug CSR, bit valid
    input  wire [ 3:0] i_hcsr_idx,
    input  wire [ 4:0] i_hcsr_pos,
    input  wire        i_hcsr_wbit,

    // Debug module
    input  wire        i_haltreq,
    input  wire        i_resumereq,     // pulse
    input  wire        i_resethaltreq,  // halt at the first fetch out of reset
    output wire        o_halted,
    output wire        o_hold,          // in Debug Mode or stepping (irq mask), or halting out of reset
    output wire [31:0] o_pc,            // the halted hart's pc

    input  wire        i_exec,          // pulse, while halted
    input  wire [31:0] i_inj_rdt,       // injected instruction beat
    output wire        o_inj_beat2,     // second beat of a split injection

    input  wire        i_csr_req,       // debug module access, bit valid
    input  wire        i_csr_we,
    input  wire [ 3:0] i_csr_addr,
    input  wire [ 4:0] i_csr_pos,
    input  wire        i_csr_wbit,

    output reg         o_csr_rbit       // to the debug module and serv_top
);

    localparam [2:0] C_EBREAK = 3'd1, C_TRIGGER = 3'd2, C_HALTREQ = 3'd3,
                     C_STEP = 3'd4, C_RESETHALT = 3'd5;

    localparam [2:0] S_RUN = 3'd0, S_HALTED = 3'd1, S_INJ0 = 3'd2, S_INJ1 = 3'd3,
                     S_XRUN = 3'd4;  // executing an injected instruction

    reg [2:0] state;

    // ------------------------------------------------------------------
    // Debug configuration: dcsr bits (debug module reset), triggers (hart
    // reset for dmode 0, debug module reset for dmode 1), tcontrol and
    // tselect (hart reset)

    reg        ebreakm;
    reg        step;
    reg        tsel;
    reg [1:0]  t_dmode, t_hit, t_act, t_m, t_exec;  // t_act: action 1
    reg [31:0] t_adr [0:1];
    reg        mte, mpte;  // tcontrol (hart reset)

    // ------------------------------------------------------------------
    // Fetch tracking

    // Mirror of serv_aligner's ctrl_misal: set between the two memory
    // fetches of an instruction at pc[1] = 1
    reg  misal;
    reg  issued;  // a fetch is out to memory
    reg  go;      // the fetch decided on last cycle may go out
    reg  inj_rdy; // the injected beat (registered in the DM) is valid
    wire first = !misal;  // this fetch starts an instruction
    wire [31:0] pc = i_cpu_ibus_adr;

    wire fetch_ack = i_ibus_ack;  // the arbiter only acks our fetches
    // An instruction reaches the core
    wire insn_ack = o_cpu_ibus_ack & (!pc[1] | misal);

    // ebreak in the fetched word (first fetch)
    wire is_ebreak = pc[1] ? (i_ibus_rdt[31:16] == 16'h9002) :
                     ((i_ibus_rdt == 32'h0010_0073) |
                      ((i_ibus_rdt[1:0] != 2'b11) & (i_ibus_rdt[15:0] == 16'h9002)));
    // (not when an action 0 trigger already made it a breakpoint exception)
    wire ebreak_halt = (state == S_RUN) & fetch_ack & !i_ibus_err & first & ebreakm & is_ebreak &
                       !o_bkpt;

    reg  resethalt_pend;
    reg  step_act;   // stepping: one instruction
    reg  step_done;  // ... has been passed on
    reg  skip_trig;  // first instruction after resume ignores action 1 triggers

    // Triggers compare the whole pc (tdata2 with bit 0 set never matches).
    // Action 1 fires unless just resumed; action 0 while tcontrol.mte.
    wire [1:0] t_match, fire_dm, fire_bp;
    genvar t;
    generate
        for (t = 0; t < 2; t = t + 1) begin : gen_trig
            assign t_match[t] = t_exec[t] & t_m[t] & (pc == t_adr[t]);
        end
    endgenerate
    // A step that is done halts first: the next instruction's triggers
    // fire only once the hart goes to execute it
    wire step_halt = step_act & step_done;
    assign fire_dm = t_match & t_act & {2{!skip_trig & !step_halt}};
    assign fire_bp = t_match & ~t_act & {2{mte & !step_halt}};
    wire trig = |fire_dm;

    // A new instruction's fetch, not yet decided on. The decision is
    // registered (go): the fetch goes out a cycle later, and once go is
    // set it is not revisited, so a fetch is never cut off
    wire decide = i_cpu_ibus_cyc & first & !issued & !go;
    wire run_halt = (state == S_RUN) & decide &
                    (resethalt_pend | i_haltreq | trig | step_halt);
    wire xrun_halt = (state == S_XRUN) & decide;
    wire bp_take = (state == S_RUN) & decide & !run_halt & |fire_bp;
    wire dm_take = run_halt & !resethalt_pend & !i_haltreq & trig;

    reg [2:0] cause;
    reg [2:0] new_cause;
    always @(*) begin
        if (resethalt_pend) new_cause = C_RESETHALT;
        else if (i_haltreq) new_cause = C_HALTREQ;
        else if (trig) new_cause = C_TRIGGER;
        else new_cause = C_STEP;
    end

    // ------------------------------------------------------------------
    // Instruction bus

    wire inj = (state == S_INJ0) | (state == S_INJ1);

    assign o_ibus_adr = pc;
    assign o_ibus_stb = i_cpu_ibus_cyc & (state == S_RUN | state == S_XRUN) &
                        (issued | go | !first);

    // Injected beats are acked on their second cycle (the DM registers
    // the beat it formats from this hart's pc and beat)
    assign o_cpu_ibus_ack = inj ? (i_cpu_ibus_cyc & inj_rdy) : (i_ibus_ack & !ebreak_halt);
    assign o_cpu_ibus_rdt = inj ? i_inj_rdt : i_ibus_rdt;
    assign o_cpu_ibus_err = !inj & i_ibus_err;
    assign o_inj_beat2 = (state == S_INJ1);

    always @(posedge i_clk) begin
        if (i_rst) begin
            state          <= S_RUN;
            misal          <= 1'b0;
            issued         <= 1'b0;
            go             <= 1'b0;
            inj_rdy        <= 1'b0;
            step_act       <= 1'b0;
            step_done      <= 1'b0;
            skip_trig      <= 1'b0;
            resethalt_pend <= i_resethaltreq;
            cause          <= 3'd0;
            o_bkpt         <= 1'b0;
        end else begin
            if (o_ibus_stb & !i_ibus_ack) issued <= 1'b1;
            if (fetch_ack) issued <= 1'b0;
            go      <= (state == S_RUN | state == S_XRUN) & decide & !(run_halt | xrun_halt);
            inj_rdy <= inj & !o_cpu_ibus_ack;

            if (o_cpu_ibus_ack & pc[1]) misal <= !misal;

            // Breakpoint exception: the instruction becomes ebreak
            if (bp_take) o_bkpt <= 1'b1;
            if (insn_ack) o_bkpt <= 1'b0;

            case (state)
                S_RUN: begin
                    if (insn_ack) begin
                        skip_trig <= 1'b0;
                        if (step_act) step_done <= 1'b1;
                    end
                    if (run_halt) begin
                        state          <= S_HALTED;
                        cause          <= new_cause;
                        resethalt_pend <= 1'b0;
                    end else if (ebreak_halt) begin
                        state <= S_HALTED;
                        cause <= C_EBREAK;
                    end
                end

                S_HALTED: begin
                    if (i_exec) begin
                        state <= S_INJ0;
                    end else if (i_resumereq) begin
                        step_act  <= step;
                        step_done <= 1'b0;
                        skip_trig <= 1'b1;
                        state     <= S_RUN;
                    end
                end

                // Injected word: one beat, or two if pc[1] (the aligner
                // takes the low half from the first word's upper half)
                S_INJ0: if (o_cpu_ibus_ack) state <= pc[1] ? S_INJ1 : S_XRUN;
                S_INJ1: if (o_cpu_ibus_ack) state <= S_XRUN;

                S_XRUN: if (xrun_halt) state <= S_HALTED;

                default: state <= S_RUN;
            endcase
        end
    end

    assign o_dmode = (state != S_RUN);
    assign o_halted = (state == S_HALTED);
    assign o_hold = (state != S_RUN) | resethalt_pend | step_act;
    assign o_pc = pc;

    // ------------------------------------------------------------------
    // Debug CSRs, bit serial

    wire       dm   = i_csr_req;
    wire       en   = dm | i_hcsr_en;
    wire [3:0] idx  = dm ? i_csr_addr : i_hcsr_idx;
    wire [4:0] pos  = dm ? i_csr_pos : i_hcsr_pos;
    wire       wbit = dm ? i_csr_wbit : i_hcsr_wbit;
    wire       wr   = en & (dm ? i_csr_we : 1'b1);
    wire       dacc = dm | o_dmode;  // from Debug Mode
    // tdata1/tdata2 of a dmode 1 trigger: Debug Mode writes only
    wire       twr  = wr & (dacc | !t_dmode[tsel]);

    wire p0 = (pos == 5'd0),  p2 = (pos == 5'd2),  p3 = (pos == 5'd3);
    wire p6 = (pos == 5'd6),  p7 = (pos == 5'd7),  p8 = (pos == 5'd8);
    wire p12 = (pos == 5'd12), p15 = (pos == 5'd15), p22 = (pos == 5'd22);
    wire p24 = (pos == 5'd24), p27 = (pos == 5'd27), p31 = (pos == 5'd31);

    always @(*) begin
        case (idx)
            4'd0: o_csr_rbit = p0 & tsel;                                   // tselect
            4'd1: o_csr_rbit = (p2 & t_exec[tsel]) | (p6 & t_m[tsel]) |     // tdata1: mcontrol6
                               (p12 & t_act[tsel]) | (p22 & t_hit[tsel]) |
                               (p27 & t_dmode[tsel]) | (pos == 5'd29) | (pos == 5'd30);  // type 6
            4'd2: o_csr_rbit = t_adr[tsel][0];                              // tdata2
            4'd4: o_csr_rbit = p6 | p24;                                    // tinfo: version 1, type 6
            4'd5: o_csr_rbit = (p3 & mte) | (p7 & mpte);                    // tcontrol
            4'd8: o_csr_rbit = (pos == 5'd30) | (p15 & ebreakm) |           // dcsr: debugver 4,
                               (p6 & cause[0]) | (p7 & cause[1]) |          // prv 3
                               (p8 & cause[2]) | (p2 & step) | (pos[4:1] == 4'd0);
            default: o_csr_rbit = 1'b0;                                     // dpc (hart), others
        endcase
    end

    // tdata1 bits this trigger does not support: load, store, match,
    // action > 1, size, select, type != 6. u, s, uncertainen, chain, vu,
    // vs, hit1, uncertain read 0 (hard-wired). action 1 needs dmode 1.
    wire new_dmode = dacc ? wbit : t_dmode[tsel];
    wire t1_bad = wbit ? ((pos <= 5'd1) | (pos >= 5'd7 & pos <= 5'd10) |
                          (pos >= 5'd13 & pos <= 5'd18) | (pos == 5'd21) |
                          p31 | (pos == 5'd28)) :
                         ((pos == 5'd29) | (pos == 5'd30));
    reg  bad;
    wire bad_now = (!p0 & bad) | t1_bad | (p27 & !new_dmode & t_act[tsel]);

    // Back to disabled: on a hart reset the triggers with dmode 0
    // (software's), on a debug module reset (dmactive 0, also while no
    // debugger is attached) those with dmode 1 (the debugger's)
    wire [1:0] t_clr = ({2{i_rst}} & ~t_dmode) | ({2{i_dbg_rst}} & t_dmode);

    always @(posedge i_clk) begin
        if (i_rst) begin
            mte  <= 1'b0;
            mpte <= 1'b0;
        end else if (wr & (idx == 4'd5) & (p3 | p7)) begin
            if (p3) mte  <= wbit;
            if (p7) mpte <= wbit;
        end else if (i_trap & !o_dmode) begin
            mpte <= mte;
            mte  <= 1'b0;
        end else if (i_mret & !o_dmode) begin
            mte <= mpte;
        end

        if (i_dbg_rst) begin
            ebreakm <= 1'b0;
            step    <= 1'b0;
        end
        begin
            if (i_rst) tsel <= 1'b0;
            t_dmode <= t_dmode & ~({2{i_dbg_rst}});
            t_hit  <= (t_hit | (fire_dm & {2{dm_take}}) | (fire_bp & {2{bp_take}})) & ~t_clr;
            t_act  <= t_act & ~t_clr;
            t_m    <= t_m & ~t_clr;
            t_exec <= t_exec & ~t_clr;
            if (t_clr[0]) t_adr[0] <= 32'd0;
            if (t_clr[1]) t_adr[1] <= 32'd0;

            if (wr & (idx == 4'd0) & p0) tsel <= wbit;

            if (twr & (idx == 4'd1)) begin
                bad <= bad_now;
                if (p2)  t_exec[tsel] <= wbit;
                if (p6)  t_m[tsel]    <= wbit;
                if (p12) t_act[tsel]  <= wbit;
                if (p22) t_hit[tsel]  <= wbit;
                if (p27) t_dmode[tsel] <= new_dmode;
                if (p31 & bad_now) begin  // unsupported: disabled
                    t_exec[tsel] <= 1'b0;
                    t_m[tsel]    <= 1'b0;
                    t_act[tsel]  <= 1'b0;
                end
            end

            // tdata2 rotates through bit 0 on any access
            if (en & (idx == 4'd2))
                t_adr[tsel] <= {twr ? wbit : t_adr[tsel][0], t_adr[tsel][31:1]};

            if (wr & dacc & (idx == 4'd8) & !i_dbg_rst) begin
                if (p15) ebreakm <= wbit;
                if (p2)  step    <= wbit;
            end
        end
    end

endmodule

`default_nettype wire

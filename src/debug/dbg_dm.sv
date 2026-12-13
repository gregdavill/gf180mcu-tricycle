// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module dbg_dm #(
    parameter int unsigned NUM_HARTS = 1,
    parameter int unsigned MEMSIZE = 512
) (
    input wire clk,
    input wire rst_n,

    input  wire         req_tgl,
    input  wire  [ 6:0] req_addr,
    input  wire  [31:0] req_data,
    input  wire  [ 1:0] req_op,
    output logic        ack_tgl,
    output logic [31:0] rsp_data,

    output logic ndmreset,
    input  wire  sys_rst_n,

    output logic                 hart_dbg_rst,
    output logic [NUM_HARTS-1:0] hart_reset,
    output logic [NUM_HARTS-1:0] hart_haltreq,
    output logic [NUM_HARTS-1:0] hart_resumereq,
    output logic [NUM_HARTS-1:0] hart_resethaltreq,
    input  wire  [NUM_HARTS-1:0] hart_halted,
    input  wire  [NUM_HARTS-1:0] hart_in_reset,
    input  wire  [         31:0] hart_pc[NUM_HARTS],

    output logic [NUM_HARTS-1:0] hart_exec,
    output logic [NUM_HARTS-1:0] hart_x0real,
    output logic [         31:0] inj_rdt,
    input  wire  [NUM_HARTS-1:0] hart_inj_beat2,

    output logic [NUM_HARTS-1:0] hart_csr_req,
    output logic                 hart_csr_we,
    output logic [          3:0] hart_csr_addr,
    output logic [          4:0] hart_csr_pos,
    output logic                 hart_csr_wbit,
    input  wire  [NUM_HARTS-1:0] hart_csr_rbit,

    output logic                         cm_req,
    output logic [        NUM_HARTS-1:0] cm_sel,
    output logic                         cm_we,
    output logic [$clog2(MEMSIZE)-1:0]   cm_adr,
    output logic [                  7:0] cm_wdat,
    input  wire  [                  7:0] cm_rdat[NUM_HARTS],

    output logic       sb_req,
    output logic [3:0] sb_idx,
    output logic       sb_mem,
    input  wire        sb_gnt,
    input  wire        sb_err,
    output logic       sb_tx_vld,
    output logic       sb_tx,
    input  wire        sb_rx_vld,
    input  wire        sb_rx
);

    // -- Constants ------------------------------------------------------------
    localparam logic [6:0] A_DATA0 = 7'h04, A_DMCONTROL = 7'h10, A_DMSTATUS = 7'h11,
                           A_ABSTRACTCS = 7'h16, A_COMMAND = 7'h17, A_ABSTRACTAUTO = 7'h18,
                           A_PROGBUF0 = 7'h20, A_PROGBUF1 = 7'h21, A_HALTSUM0 = 7'h40;

    localparam logic [2:0] ERR_NONE = 3'd0, ERR_BUSY = 3'd1, ERR_NOTSUP = 3'd2,
                           ERR_EXC = 3'd3, ERR_HALTRESUME = 3'd4;

    localparam logic [31:0] MISA = 32'h4000_0104;
    localparam logic [31:0] JALR_0 = 32'h0000_0067;

    localparam logic [2:0] K_RF = 3'd0,
                           K_HCSR = 3'd1,
                           K_DPC = 3'd2,
                           K_MISA = 3'd3,
                           K_MHARTID = 3'd4,
                           K_BAD = 3'd5;

    // -- DMI request capture --------------------------------------------------
    (* keep *) logic req_s1;
    logic req_s2;
    logic dmi_req;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            req_s1  <= 1'b0;
            req_s2  <= 1'b0;
            dmi_req <= 1'b0;
        end else begin
            req_s1  <= req_tgl;
            req_s2  <= req_s1;
            dmi_req <= req_s1 ^ req_s2;
        end
    end

    // -- Register address decode ----------------------------------------------
    logic        d_req, d_wr, sba_hit;
    logic [31:0] sba_rdata;
    logic a_data0, a_dmcontrol, a_dmstatus, a_abstractcs, a_command, a_abstractauto,
          a_progbuf0, a_progbuf1, a_haltsum0, a_sba;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            d_req <= 1'b0;
            d_wr  <= 1'b0;
            {a_data0, a_dmcontrol, a_dmstatus, a_abstractcs, a_command, a_abstractauto,
             a_progbuf0, a_progbuf1, a_haltsum0, a_sba} <= '0;
        end else begin
            d_req <= dmi_req;
            if (dmi_req) begin
                d_wr           <= (req_op == 2'd2);
                a_data0        <= (req_addr == A_DATA0);
                a_dmcontrol    <= (req_addr == A_DMCONTROL);
                a_dmstatus     <= (req_addr == A_DMSTATUS);
                a_abstractcs   <= (req_addr == A_ABSTRACTCS);
                a_command      <= (req_addr == A_COMMAND);
                a_abstractauto <= (req_addr == A_ABSTRACTAUTO);
                a_progbuf0     <= (req_addr == A_PROGBUF0);
                a_progbuf1     <= (req_addr == A_PROGBUF1);
                a_haltsum0     <= (req_addr == A_HALTSUM0);
                a_sba          <= sba_hit;
            end
        end
    end
    wire dmi_wr = d_req && d_wr;

    // -- Hart selection -------------------------------------------------------
    logic        dmactive;
    logic        ndm_pend;
    logic [ 9:0] hartsel;
    logic [NUM_HARTS-1:0] haltreq_r, hartreset_r, resethaltreq_r, havereset, resumeack,
                          resume_pend, resume_sent;

    localparam int unsigned SW = $clog2(NUM_HARTS + 1);
    logic                 sel_exists;
    logic [       SW-1:0] sel;
    logic [NUM_HARTS-1:0] sel_oh;

    logic        sel_halted, sel_in_reset, sel_havereset, sel_resumeack, sel_hartreset,
                 sel_csr_rbit, sel_inj_beat2;
    logic [31:0] sel_pc_in;
    logic [ 7:0] sel_cm_rdat;
    always_comb begin
        sel_halted    = 1'b0;
        sel_in_reset  = 1'b0;
        sel_havereset = 1'b0;
        sel_resumeack = 1'b0;
        sel_hartreset = 1'b0;
        sel_csr_rbit  = 1'b0;
        sel_inj_beat2 = 1'b0;
        sel_pc_in     = '0;
        sel_cm_rdat   = '0;
        for (int k = 0; k < NUM_HARTS; k++) begin
            if (sel_oh[k]) begin
                sel_halted    = sel_halted | hart_halted[k];
                sel_in_reset  = sel_in_reset | hart_in_reset[k];
                sel_havereset = sel_havereset | havereset[k];
                sel_resumeack = sel_resumeack | resumeack[k];
                sel_hartreset = sel_hartreset | hartreset_r[k];
                sel_csr_rbit  = sel_csr_rbit | hart_csr_rbit[k];
                sel_inj_beat2 = sel_inj_beat2 | hart_inj_beat2[k];
                sel_pc_in     = sel_pc_in | hart_pc[k];
                sel_cm_rdat   = sel_cm_rdat | cm_rdat[k];
            end
        end
    end
    wire sel_unavail = sel_in_reset;
    wire sel_running = sel_exists && !sel_halted && !sel_in_reset;

    // -- Hart control outputs -------------------------------------------------
    logic [31:0] sel_pc;
    always_ff @(posedge clk) sel_pc <= sel_pc_in;
    wire sel_pc_zero = (sel_pc == 32'd0);

    assign hart_dbg_rst = !dmactive;
    assign hart_haltreq = haltreq_r;
    assign hart_resethaltreq = resethaltreq_r;
    assign hart_reset = hartreset_r;

    logic [2:0] settle;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) settle <= '0;
        else if (!sel_halted) settle <= '0;
        else if (settle != 3'd7) settle <= settle + 3'd1;
    end
    wire settled = sel_halted && (settle == 3'd7);

    // -- Register number decode -----------------------------------------------
    function automatic logic [8:0] decode(input logic [15:0] regno);
        if (regno[15:5] == 11'h080) return {K_RF, 1'b0, regno[4:0]};
        case (regno)
            16'h0340: return {K_RF, 6'd32};
            16'h0305: return {K_RF, 6'd33};
            16'h0341: return {K_RF, 6'd34};
            16'h0343: return {K_RF, 6'd35};
            16'h07a0: return {K_HCSR, 6'd0};
            16'h07a1: return {K_HCSR, 6'd1};
            16'h07a2: return {K_HCSR, 6'd2};
            16'h07a4: return {K_HCSR, 6'd4};
            16'h07a5: return {K_HCSR, 6'd5};
            16'h07b0: return {K_HCSR, 6'd8};
            16'h07b1: return {K_DPC, 6'd0};
            16'h0301: return {K_MISA, 6'd0};
            16'h0f14: return {K_MHARTID, 6'd0};
            default:  return {K_BAD, 6'd0};
        endcase
    endfunction

    // -- Abstract command state -----------------------------------------------
    logic        c_ok;
    logic [ 2:0] c_kind;
    logic [ 5:0] c_idx;
    logic        c_write, c_transfer, c_postexec, c_postinc;

    logic [ 2:0] cmderr;
    logic        busy;
    logic        autoexec_data;
    logic [ 1:0] autoexec_pb;
    logic        start;

    // -- Execution state ------------------------------------------------------
    typedef enum logic [3:0] {
        X_IDLE,
        X_WAIT,
        X_RD,
        X_WR,
        X_CSR,
        X_PB0,
        X_PB,
        X_PBEND,
        X_SLOT,
        X_GOTO,
        X_EXEC,
        X_EXECW,
        X_DONE
    } xstate_t;
    xstate_t xstate;
    xstate_t x_after;
    xstate_t x_ret;
    xstate_t x_goto_ret;
    xstate_t x_slot_ret;

    // -- Datapath registers ---------------------------------------------------
    logic [31:0] data0;
    logic [31:0] progbuf[2];
    logic [31:0] inj_word;
    logic [ 7:0] bbuf;
    logic [ 1:0] b_byte;
    logic [ 1:0] b_ph;
    logic [ 4:0] cnt;
    logic [ 1:0] pb_ptr;
    logic [ 1:0] pb_ran;
    logic        slot_pc;
    logic        x0real;
    logic        relay;
    logic        relay_split;
    logic        beat2_q;

    logic [ 1:0] pb_isend, pb_isfence;
    wire  [31:0] pb_word = progbuf[pb_ptr[0]];
    wire         pb_end = pb_ptr[1] || pb_isend[pb_ptr[0]];
    wire         pb_fence = pb_isfence[pb_ptr[0]];
    wire  [31:0] slot_src = slot_pc ? sel_pc : data0;

    assign inj_rdt = !relay ? inj_word : !relay_split ? JALR_0 :
                     beat2_q ? 32'h0 : {JALR_0[15:0], 16'h0};

    // -- Core memory and CSR interface ----------------------------------------
    assign hart_csr_we   = c_write;
    assign hart_csr_pos  = cnt;
    assign hart_csr_wbit = data0[0];
    assign hart_csr_req = sel_oh & {NUM_HARTS{xstate == X_CSR}};

    assign cm_req  = (xstate == X_RD) || (xstate == X_WR) || (xstate == X_SLOT);
    assign cm_we   = ((xstate == X_WR) && (b_ph == 2'd3)) || ((xstate == X_SLOT) && b_ph[0]);
    assign cm_adr  = ~{1'b0, (xstate == X_SLOT) ? 6'd0 : c_idx, b_byte};
    assign cm_wdat = bbuf;
    assign cm_sel = sel_oh & {NUM_HARTS{cm_req && b_ph != 2'd2}};

    assign hart_x0real = sel_oh & {NUM_HARTS{x0real}};

    // -- DMSTATUS and read data -----------------------------------------------
    logic [31:0] dmstatus;
    always_comb begin
        dmstatus = 32'd0;
        dmstatus[24] = ndmreset || ndm_pend;
        dmstatus[22] = 1'b1;
        dmstatus[19] = sel_havereset;
        dmstatus[18] = sel_havereset;
        dmstatus[17] = sel_resumeack;
        dmstatus[16] = sel_resumeack;
        dmstatus[15] = !sel_exists;
        dmstatus[14] = !sel_exists;
        dmstatus[13] = sel_unavail;
        dmstatus[12] = sel_unavail;
        dmstatus[11] = sel_running;
        dmstatus[10] = sel_running;
        dmstatus[9]  = sel_halted;
        dmstatus[8]  = sel_halted;
        dmstatus[7]  = 1'b1;
        dmstatus[5]  = 1'b1;
        dmstatus[3:0] = 4'd3;
    end

    logic [31:0] haltsum0;
    always_comb begin
        haltsum0 = 32'd0;
        for (int k = 0; k < NUM_HARTS && k < 32; k++) haltsum0[k] = hart_halted[k];
    end

    wire [31:0] dmi_rdata =
        ({32{a_data0}}        & data0) |
        ({32{a_dmcontrol}}    & {2'b00, sel_hartreset, 3'b000, hartsel, 10'd0, 4'd0, ndmreset,
                                 dmactive}) |
        ({32{a_dmstatus}}     & dmstatus) |
        ({32{a_abstractcs}}   & {3'd0, 5'd2, 11'd0, busy, 1'b0, cmderr, 4'd0, 4'd1}) |
        ({32{a_abstractauto}} & {14'd0, autoexec_pb, 15'd0, autoexec_data}) |
        ({32{a_progbuf0}}     & progbuf[0]) |
        ({32{a_progbuf1}}     & progbuf[1]) |
        ({32{a_haltsum0}}     & haltsum0) |
        ({32{a_sba}}          & sba_rdata);

    wire dmi_wr_ok = dmactive && dmi_wr && !busy;


    // -- System bus access ----------------------------------------------------
    dbg_sba u_sba (
        .clk      (clk),
        .rst_n    (rst_n),
        .dmi_req  (dmi_req),
        .req_addr (req_addr),
        .req_data (req_data),
        .req_op   (req_op),
        .dmactive (dmactive),
        .deact    (dmi_req && req_op == 2'd2 && req_addr == A_DMCONTROL && !req_data[0]),
        .hit      (sba_hit),
        .rdata    (sba_rdata),
        .sys_rst_n(sys_rst_n),
        .m_req    (sb_req),
        .m_idx    (sb_idx),
        .m_mem    (sb_mem),
        .m_gnt    (sb_gnt),
        .m_err    (sb_err),
        .m_tx_vld (sb_tx_vld),
        .m_tx     (sb_tx),
        .m_rx_vld (sb_rx_vld),
        .m_rx     (sb_rx)
    );

    wire start_next = dmactive && !busy && !start && cmderr == ERR_NONE && d_req &&
                      ((d_wr && a_command) ||
                       (a_data0 && autoexec_data) ||
                       (a_progbuf0 && autoexec_pb[0]) ||
                       (a_progbuf1 && autoexec_pb[1]));

    // -- Control state machine ------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ack_tgl        <= 1'b0;
            dmactive       <= 1'b0;
            ndmreset       <= 1'b0;
            hartsel        <= '0;
            sel_exists     <= 1'b1;
            sel            <= '0;
            sel_oh         <= NUM_HARTS'(1);
            haltreq_r      <= '0;
            hartreset_r    <= '0;
            resethaltreq_r <= '0;
            havereset      <= '1;
            resumeack      <= '0;
            resume_pend    <= '0;
            resume_sent    <= '0;
            cmderr         <= ERR_NONE;
            busy           <= 1'b0;
            autoexec_data  <= 1'b0;
            autoexec_pb    <= '0;
            start          <= 1'b0;
            xstate         <= X_IDLE;
            x0real         <= 1'b0;
            hart_resumereq <= '0;
            hart_exec      <= '0;
            ndm_pend       <= 1'b0;
        end else begin
            hart_resumereq <= '0;
            hart_exec      <= '0;
            start          <= start_next;
            ndm_pend       <= ndmreset || (ndm_pend && !sys_rst_n);

            havereset <= havereset | hart_in_reset;

            for (int k = 0; k < NUM_HARTS; k++) begin
                if (resume_pend[k]) begin
                    if (hart_halted[k] && !resume_sent[k]) begin
                        hart_resumereq[k] <= 1'b1;
                        resume_sent[k]    <= 1'b1;
                    end else if (!hart_halted[k] && !hart_in_reset[k] && !hart_resumereq[k]) begin
                        resume_pend[k] <= 1'b0;
                        resume_sent[k] <= 1'b0;
                        resumeack[k]   <= 1'b1;
                    end
                end
            end

            if (d_req) ack_tgl <= req_s2;

            if (dmi_wr && a_dmcontrol) begin
                dmactive <= req_data[0];
                if (!req_data[0]) begin
                    ndmreset       <= 1'b0;
                    hartsel        <= '0;
                    sel_exists     <= 1'b1;
                    sel            <= '0;
                    sel_oh         <= NUM_HARTS'(1);
                    haltreq_r      <= '0;
                    hartreset_r    <= '0;
                    resethaltreq_r <= '0;
                    resume_pend    <= '0;
                    resume_sent    <= '0;
                    cmderr         <= ERR_NONE;
                    autoexec_data  <= 1'b0;
                    autoexec_pb    <= '0;
                end else begin : b_dmcontrol
                    logic [9:0] hs;
                    hs = busy ? hartsel : req_data[25:16];
                    hartsel    <= hs;
                    sel_exists <= (32'(hs) < NUM_HARTS);
                    sel        <= (32'(hs) < NUM_HARTS) ? hs[SW-1:0] : '0;
                    for (int k = 0; k < NUM_HARTS; k++) sel_oh[k] <= (32'(hs) == k);
                    ndmreset <= req_data[1];
                    if (32'(hs) < NUM_HARTS) begin
                        hartreset_r[hs] <= req_data[29];
                        if (!busy) begin
                            haltreq_r[hs] <= req_data[31];
                            if (req_data[28]) havereset[hs] <= 1'b0;
                            if (req_data[3]) resethaltreq_r[hs] <= 1'b1;
                            if (req_data[2]) resethaltreq_r[hs] <= 1'b0;
                            if (req_data[30] && !req_data[31]) begin
                                resumeack[hs]   <= 1'b0;
                                resume_pend[hs] <= 1'b1;
                                resume_sent[hs] <= 1'b0;
                            end
                        end
                    end
                end
            end

            if (dmactive && d_req && busy && cmderr == ERR_NONE &&
                (a_data0 || a_progbuf0 || a_progbuf1 ||
                 (d_wr && (a_command || a_abstractcs || a_abstractauto))))
                cmderr <= ERR_BUSY;

            if (dmi_wr_ok && a_abstractcs) cmderr <= cmderr & ~req_data[10:8];
            if (dmi_wr_ok && a_abstractauto) begin
                autoexec_data <= req_data[0];
                autoexec_pb   <= req_data[17:16];
            end

            if (start) begin
                busy <= 1'b1;
                if (!c_ok) begin
                    cmderr <= ERR_NOTSUP;
                    xstate <= X_DONE;
                end else if (!sel_halted) begin
                    cmderr <= ERR_HALTRESUME;
                    xstate <= X_DONE;
                end else if (c_transfer && c_kind == K_BAD) begin
                    cmderr <= ERR_EXC;
                    xstate <= X_DONE;
                end else begin
                    xstate <= X_WAIT;
                end
            end

            case (xstate)
                X_WAIT: if (settled) begin
                    if (!c_transfer) begin
                        xstate <= x_after;
                    end else begin
                        case (c_kind)
                            K_RF: begin
                                if (c_idx == 6'd0) xstate <= x_after;
                                else xstate <= xstate_t'(c_write ? X_WR : X_RD);
                            end
                            K_HCSR: xstate <= X_CSR;
                            K_DPC: begin
                                if (!c_write) xstate <= x_after;
                                else xstate <= X_SLOT;
                            end
                            default: xstate <= x_after;
                        endcase
                    end
                end

                X_RD: if (b_ph == 2'd2 && cnt[2:0] == 3'd7 && b_byte == 2'd3) xstate <= x_after;
                X_WR: if (b_ph == 2'd3 && b_byte == 2'd3) xstate <= x_after;
                X_CSR: if (cnt == 5'd31) xstate <= x_after;

                X_PB0: xstate <= X_SLOT;

                X_SLOT: if (b_ph[0] && b_byte == 2'd3) xstate <= x_slot_ret;

                X_PB: begin
                    if (pb_end) begin
                        xstate <= X_PBEND;
                    end else if (!pb_fence) begin
                        hart_exec <= sel_oh;
                        xstate         <= X_EXEC;
                    end
                end

                X_PBEND: begin
                    if (pb_ran == 2'd0) begin
                        xstate <= X_DONE;
                    end else begin
                        if (sel_pc != {28'd0, pb_ran, 2'b00}) cmderr <= ERR_EXC;
                        xstate <= X_GOTO;
                    end
                end

                X_GOTO: begin
                    hart_exec <= sel_oh;
                    x0real         <= 1'b1;
                    xstate         <= X_EXEC;
                end

                X_EXEC: if (!sel_halted) xstate <= X_EXECW;
                X_EXECW: if (settled) begin
                    xstate <= x_ret;
                    x0real <= 1'b0;
                end

                X_DONE: begin
                    busy   <= 1'b0;
                    xstate <= X_IDLE;
                end
                default: ;
            endcase
        end
    end

    // -- Datapath sequencing --------------------------------------------------
    always_ff @(posedge clk) begin
        beat2_q <= sel_inj_beat2;
        if (d_req) rsp_data <= dmi_rdata;

        if (dmi_wr && a_dmcontrol && !req_data[0]) begin
            data0      <= '0;
            progbuf[0] <= '0;
            progbuf[1] <= '0;
            pb_isend   <= '0;
            pb_isfence <= '0;
        end
        if (dmi_wr_ok) begin
            if (a_data0) data0 <= req_data;
            for (int k = 0; k < 2; k++) begin
                if (k == 0 ? a_progbuf0 : a_progbuf1) begin
                    progbuf[k]    <= req_data;
                    pb_isend[k]   <= (req_data == 32'h0010_0073) ||
                                     (req_data[1:0] != 2'b11 && req_data[15:0] == 16'h9002);
                    pb_isfence[k] <= (req_data[6:0] == 7'b0001111);
                end
            end
            if (a_command) begin : b_command
                logic [8:0] d;
                d = decode(req_data[15:0]);
                c_ok       <= (req_data[31:24] == 8'd0) &&
                              (!req_data[17] || req_data[22:20] == 3'd2);
                c_kind     <= d[8:6];
                c_idx      <= d[5:0];
                c_postinc  <= req_data[19];
                c_postexec <= req_data[18];
                c_transfer <= req_data[17];
                c_write    <= req_data[16];
            end
        end

        if (start) begin
            x_after <= xstate_t'(c_postexec ? X_PB0 : X_DONE);
            relay   <= 1'b0;
        end

        case (xstate)
            X_WAIT: if (settled) begin
                b_byte  <= '0;
                cnt     <= '0;
                b_ph    <= c_write ? 2'd2 : 2'd0;
                slot_pc    <= 1'b0;
                x_slot_ret <= X_GOTO;
                x_goto_ret <= x_after;
                hart_csr_addr <= c_idx[3:0];
                if (c_transfer && !c_write) begin
                    case (c_kind)
                        K_RF:      if (c_idx == 6'd0) data0 <= 32'd0;
                        K_DPC:     data0 <= sel_pc;
                        K_MISA:    data0 <= MISA;
                        K_MHARTID: data0 <= 32'(sel);
                        default: ;
                    endcase
                end
            end

            X_RD: begin
                case (b_ph)
                    2'd0: b_ph <= 2'd1;
                    2'd1: begin
                        bbuf <= sel_cm_rdat;
                        b_ph <= 2'd2;
                    end
                    default: begin
                        data0 <= {bbuf[0], data0[31:1]};
                        bbuf  <= {1'b0, bbuf[7:1]};
                        cnt   <= cnt + 5'd1;
                        if (cnt[2:0] == 3'd7) begin
                            b_byte <= b_byte + 2'd1;
                            b_ph   <= 2'd0;
                        end
                    end
                endcase
            end

            X_WR: begin
                if (b_ph == 2'd2) begin
                    bbuf  <= {data0[0], bbuf[7:1]};
                    data0 <= {data0[0], data0[31:1]};
                    cnt   <= cnt + 5'd1;
                    if (cnt[2:0] == 3'd7) b_ph <= 2'd3;
                end else begin
                    b_byte <= b_byte + 2'd1;
                    b_ph   <= 2'd2;
                end
            end

            X_CSR: begin
                data0 <= {c_write ? data0[0] : sel_csr_rbit, data0[31:1]};
                cnt   <= cnt + 5'd1;
            end

            X_PB0: begin
                pb_ptr     <= '0;
                pb_ran     <= '0;
                b_byte     <= '0;
                b_ph       <= '0;
                slot_pc    <= 1'b1;
                x_slot_ret <= X_PB;
                x_goto_ret <= X_DONE;
            end

            X_SLOT: begin
                if (!b_ph[0]) begin
                    bbuf <= slot_src[8*b_byte+:8];
                    b_ph <= 2'd1;
                end else begin
                    b_byte <= b_byte + 2'd1;
                    b_ph   <= 2'd0;
                end
            end

            X_PB: begin
                if (!pb_end) begin
                    if (pb_fence) begin
                        pb_ptr <= pb_ptr + 2'd1;
                    end else if (pb_ran == 2'd0 && !sel_pc_zero) begin
                        relay       <= 1'b1;
                        relay_split <= sel_pc[1];
                        x_ret       <= X_PB;
                    end else begin
                        relay    <= 1'b0;
                        inj_word <= pb_word;
                        pb_ptr   <= pb_ptr + 2'd1;
                        pb_ran   <= pb_ran + 2'd1;
                        x_ret    <= X_PB;
                    end
                end
            end

            X_GOTO: begin
                relay       <= 1'b1;
                relay_split <= sel_pc[1];
                x_ret       <= x_goto_ret;
            end

            X_DONE: begin
                relay <= 1'b0;
                if (c_postinc && c_transfer && c_kind == K_RF && c_idx != 6'd0 && c_idx < 6'd31)
                    c_idx <= c_idx + 6'd1;
            end
            default: ;
        endcase
    end

endmodule

`default_nettype wire

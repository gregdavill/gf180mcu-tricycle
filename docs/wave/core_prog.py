"""Program for the core waveform source (core_tb.sv): writes
build/core_prog.hex (bytes, for $readmemh), loaded into the core's SRAM
through the byte port (as COREMEM does) before the core is released.

    0x00  lui   s1, 0x40001        # peripheral (tb target) at 0x4000_1000
          lui   s0, 0xC0000        # CLIC
          addi  t0, x0, handler
          csrrw x0, mtvec, t0
          addi  t0, x0, 0x20       # enable source 5
          sw    t0, 0x80(s0)       # CLIC IE
          lw    t1, 4(s1)          # a peripheral load ...
          sw    t1, 8(s1)          # ... and store
          addi  t0, x0, 0x80
          csrrs x0, mie, t0        # mie.MTIE
          csrrsi x0, mstatus, 8    # mstatus.MIE
    loop: jal   x0, loop           # the tb raises source 5
    handler:
          lw    t0, 0x88(s0)       # CLIC NEXT
          blt   t0, x0, done       # 0xFFFF_FFFF: none pending
          sw    x0, 0(s1)          # clear the source in the peripheral
          jal   x0, handler
    done: mret
"""
def r(op, rd, f3, rs1, rs2, f7): return (f7<<25)|(rs2<<20)|(rs1<<15)|(f3<<12)|(rd<<7)|op
def i(op, rd, f3, rs1, imm): return ((imm & 0xfff)<<20)|(rs1<<15)|(f3<<12)|(rd<<7)|op
def s(op, f3, rs1, rs2, imm): return (((imm>>5)&0x7f)<<25)|(rs2<<20)|(rs1<<15)|(f3<<12)|((imm&0x1f)<<7)|op
def b(f3, rs1, rs2, imm):
    imm &= 0x1fff
    return (((imm>>12)&1)<<31)|(((imm>>5)&0x3f)<<25)|(rs2<<20)|(rs1<<15)|(f3<<12)|(((imm>>1)&0xf)<<8)|(((imm>>11)&1)<<7)|0x63
def j(rd, imm):
    imm &= 0x1fffff
    return (((imm>>20)&1)<<31)|(((imm>>1)&0x3ff)<<21)|(((imm>>11)&1)<<20)|(((imm>>12)&0xff)<<12)|(rd<<7)|0x6f
def lui(rd, imm20): return ((imm20 & 0xfffff)<<12)|(rd<<7)|0x37
def addi(rd, rs1, imm): return i(0x13, rd, 0, rs1, imm)
def lw(rd, rs1, imm): return i(0x03, rd, 2, rs1, imm)
def sw(rs2, rs1, imm): return s(0x23, 2, rs1, rs2, imm)
def sb(rs2, rs1, imm): return s(0x23, 0, rs1, rs2, imm)
def csrrw(rd, csr, rs1): return i(0x73, rd, 1, rs1, csr)
def csrrs(rd, csr, rs1): return i(0x73, rd, 2, rs1, csr)
def csrrsi(rd, csr, uimm): return i(0x73, rd, 6, uimm, csr)
def blt(rs1, rs2, off): return b(4, rs1, rs2, off)
def mret(): return 0x30200073

S0, S1, T0, T1 = 8, 9, 5, 6
MTVEC, MIE, MSTATUS = 0x305, 0x304, 0x300

def program():
    p = []
    HANDLER = 4 * 12
    p += [lui(S1, 0x40001), lui(S0, 0xC0000), addi(T0, 0, HANDLER), csrrw(0, MTVEC, T0),
          addi(T0, 0, 0x20), sw(T0, S0, 0x80), lw(T1, S1, 4), sw(T1, S1, 8),
          addi(T0, 0, 0x80), csrrs(0, MIE, T0), csrrsi(0, MSTATUS, 8)]
    p += [j(0, 0)]
    assert len(p) * 4 == HANDLER
    p += [lw(T0, S0, 0x88), blt(T0, 0, 12), sw(0, S1, 0), j(0, -12), mret()]
    return p

if __name__ == '__main__':
    import os
    os.makedirs('build', exist_ok=True)
    with open('build/core_prog.hex', 'w') as f:
        for w in program():
            for k in range(4):
                f.write(f'{(w >> (8 * k)) & 0xff:02x}\n')

.lane sck 0
.lane cs 1
.define IDLE 100

        jmp rd
        jmp wr1
        jmp wr2
        jmp wr3
        jmp wr4
        jmp cmd
        jmp bad
        jmp csh
        jmp rd_seq
        jmp wr1_seq
        jmp wr2_seq
        jmp wr3_seq
        jmp wr4_seq
        jmp cmd_cont
        jmp bad
        jmp bad

start:
csh:    set y 0                 side(cs=1, sck=0)
hold:   pull
        shift out x w4
        mov pc, x

csl:    jmp !txe csl_req        side(sck=0)
        jmp y-- csl
        jmp csh                 side(cs=1)
csl_req:
        pull
        shift out x w4
        mov pc, x

rd:     nop                     side(cs=1, sck=0)
        mov isr, osr            side(cs=0)
        set pindirs 0b0001
        set x 0xD7
        mov osr, ::x
        shift out pins w1 x8    side(sck=CLK)
        mov osr, isr            side(sck=0)
        set pindirs 0b1111
        shift out pins w4 x6    side(sck=CLK)
        set pindirs 0b0000      side(sck=CLK)
        shift out null w4 x4    side(sck=CLK)
        jmp rd_data             side(sck=CLK)
rd_seq: jmp !y rd
rd_data:
        shift in pins w4 x8     side(sck=CLK)
        push                    side(sck=0)
        set y IDLE
        jmp csl

wr1:    set y 1
        jmp wr
wr2:    set y 3
        jmp wr
wr3:    set y 5
        jmp wr
wr4:    set y 7
wr:     nop                     side(cs=1, sck=0)
        mov isr, osr            side(cs=0)
        set pindirs 0b0001
        set x 0x1C
        mov osr, ::x
        shift out pins w1 x8    side(sck=CLK)
        mov osr, isr            side(sck=0)
        set pindirs 0b1111
        shift out pins w4 x6    side(sck=CLK)
wr_data:
        pull                    side(sck=0)
        shift out pins w4 xY    side(sck=CLK)
        set y IDLE              side(sck=0)
        jmp csl
wr1_seq:
        jmp !y wr1
        set y 1
        jmp wr_data
wr2_seq:
        jmp !y wr2
        set y 3
        jmp wr_data
wr3_seq:
        jmp !y wr3
        set y 5
        jmp wr_data
wr4_seq:
        jmp !y wr4
        set y 7
        jmp wr_data

cmd:    nop                     side(cs=1, sck=0)
cmd_cont:
        shift out null w4       side(cs=0)
        shift out x w8
        mov y, x
        shift out x w8
        mov isr, null
        set pindirs 0b0001
        pull
        shift out pins w1 xY    side(sck=CLK)
        jmp !x cmd_end          side(sck=0)
        jmp x-- cmd_in
cmd_in: mov y, x
        shift in pins w2 xY     side(sck=CLK)
cmd_end:
        push                    side(sck=0)
        set y 0
        jmp hold

bad:    irq set 7
        jmp csh                 side(cs=1)

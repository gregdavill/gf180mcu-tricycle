.lane sck 0
.lane cs 1
.define IDLE 1023

        jmp rd
        jmp wdrop
        jmp wdrop
        jmp wdrop
        jmp wdrop
        jmp cmd
        jmp bad
        jmp csh
        jmp rd_seq
        jmp wdrop
        jmp wdrop
        jmp wdrop
        jmp wdrop
        jmp cmd_cont
        jmp bad
        jmp bad

start:  set pins 0b1100
        set pindirs 0b1101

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
        set x 0xC0
        mov osr, ::x
        shift out pins w1 x8    side(sck=CLK)
        mov osr, isr            side(sck=0)
        shift out pins w1 x24   side(sck=CLK)
        jmp rd_data             side(sck=0)
rd_seq: jmp !y rd
rd_data:
        set y 31
        shift in pins w1 xY     side(sck=CLK)
        push                    side(sck=0)
        set y IDLE
        jmp csl

wdrop:  pull
        jmp !y csh
        jmp csl

cmd:    nop                     side(cs=1, sck=0)
cmd_cont:
        shift out null w4       side(cs=0)
        shift out x w8
        mov y, x
        shift out x w8
        mov isr, null
        pull
        shift out pins w1 xY    side(sck=CLK)
        jmp !x cmd_end          side(sck=0)
        jmp x-- cmd_in
cmd_in: mov y, x
        shift in pins w1 xY     side(sck=CLK)
cmd_end:
        push                    side(sck=0)
        set y 0
        jmp hold

bad:    irq set 7
        jmp csh                 side(cs=1)

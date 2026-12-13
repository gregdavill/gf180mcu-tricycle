; Waveform source program for the PSM timing diagram (docs/wave/psm_tb.sv):
; for each TX word, wait for RDY, then exchange one byte, SPI mode 0, MSB
; first, and push the received byte to RX.
; Pins: 0 CS# (lane cs), 1 SCK (lane sck), 2 MOSI, 3 MISO, 4 RDY.
.lane sck 0
.lane cs 1
start:  pull                    side(cs=1, sck=0)   ; wait for a TX word
        wait 1 pin 4                                ; wait for RDY = 1
        shift out+in pins w1 x8 side(cs=0, sck=CLK) ; 8 bits out and in
        push                    side(sck=0) [1]     ; ISR to RX, 2 clocks
        jmp start               side(cs=1)

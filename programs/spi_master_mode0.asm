; SPI master mode 0: CPOL=0 CPHA=0. MSB first. Full duplex.
; uio[0] MOSI, uio[1] MISO, uio[2] SCLK, uio[3] CS_N. PINMODE=0.
; Host TX word: {byte, 8'h00}. RX ISR is MSB-first (first MISO bit in ISR[7]).
; SCLK/CS use SET POKE so MOSI is not overwritten.
.clk_div 3
.pinmode 0

    SET OE_LO, 13
    SET POKE, 11
    SET POKE, 2
loop:
    PULL BLOCK
    SET POKE, 3
    SET X, 7
bit:
    OUT UIO0, 1
    SET POKE, 10
    IN UIO1, 1
    SET POKE, 2
    JMP DJNZ_X, bit
    SET POKE, 11
    PUSH CLR
    JMP ALWAYS, loop

; SPI master mode 3: CPOL=1 CPHA=1. Idle SCLK high. Sample on rising.
; uio[0] MOSI, uio[1] MISO, uio[2] SCLK, uio[3] CS_N. PINMODE=0.
.clk_div 3
.pinmode 0

    SET OE_LO, 13
    SET POKE, 11
    SET POKE, 10
loop:
    PULL BLOCK
    SET POKE, 3
    SET X, 7
bit:
    OUT UIO0, 1
    SET POKE, 2
    SET POKE, 10
    IN UIO1, 1
    JMP DJNZ_X, bit
    SET POKE, 11
    PUSH CLR
    JMP ALWAYS, loop

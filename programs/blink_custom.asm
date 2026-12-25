; Custom blink, not UART/SPI/I2C.
; uio[7:0] push-pull outputs. Alternates 0x15 / 0x0A with long delays.
.clk_div 49
.pinmode 0

    SET OE_LO, 31
    SET OE_HI, 7
loop:
    SET OUT_LO, 21
    SET OUT_HI, 2
    DELAY 31
    DELAY 31
    SET OUT_LO, 10
    SET OUT_HI, 5
    DELAY 31
    DELAY 31
    JMP ALWAYS, loop

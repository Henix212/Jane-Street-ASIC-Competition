; UART 8N1 TX. Idle high. Tick = 1 bit time.
; Pins: uio[0] TX push-pull. PINMODE=0.
; Host TX word: {bitreverse8(byte), 8'h00} so OUT 8 emits UART LSB first.
; Default CLK_DIV=433 -> 115200 baud at 50 MHz. Use 49 for 1 Mbaud.
.clk_div 433
.pinmode 0

    SET OE_LO, 1
    SET OUT_LO, 1
loop:
    PULL BLOCK
    SET OUT_LO, 0
    OUT UIO0, 8
    SET OUT_LO, 1
    JMP ALWAYS, loop

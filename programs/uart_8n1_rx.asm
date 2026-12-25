; UART 8N1 RX. Tick = half bit time. Mid-bit samples.
; Pins: uio[1] RX input (OE left 0). PINMODE=0.
; RX word low 8 bits are bit-reversed: first UART bit lands in ISR[7].
; Default CLK_DIV=216 -> 115200 at 50 MHz. Use 24 for 1 Mbaud.
.clk_div 216
.pinmode 0

wait_idle:
    WAIT 1, UIO1
wait_start:
    WAIT 0, UIO1 DELAY 1
    SET X, 7
bit:
    IN UIO1, 1
    JMP DJNZ_X, bit
    PUSH CLR
    WAIT 1, UIO1
    JMP ALWAYS, wait_start

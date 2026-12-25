; I2C master write, open-drain SDA/SCL. Drive OE only.
; uio[0] SDA, uio[1] SCL. PINMODE=0x03. Bench pulls both lines up.
; Two TX words per transaction: {~addr_rw, 8'h00} then {~data, 8'h00}.
; OUT OE uses 1 to pull the line low, so host bits are inverted.
; ACK samples are pushed as ISR bits (SDA level). Stretch uses WAIT SCL high.
.clk_div 7
.pinmode 3

idle:
    SET OE_LO, 0
    PULL BLOCK
    SET OE_LO, 1
    DELAY 2
    SET OE_LO, 3
    SET X, 1
byte:
    SET Y, 7
bit:
    OUT OE0, 1
    SET JMP_PIN, 0
    JMP PIN_HIGH, hi
    SET OE_LO, 1
    JMP ALWAYS, wscr
hi:
    SET OE_LO, 0
wscr:
    WAIT 1, UIO1
    JMP PIN_HIGH, hi2
    SET OE_LO, 3
    JMP ALWAYS, nxt
hi2:
    SET OE_LO, 2
nxt:
    JMP DJNZ_Y, bit
    SET OE_LO, 2
    SET OE_LO, 0
    WAIT 1, UIO1
    IN UIO0, 1
    SET OE_LO, 2
    JMP X_ZERO, stop
    PULL BLOCK
    JMP DJNZ_X, byte
stop:
    SET OE_LO, 3
    SET OE_LO, 1
    SET OE_LO, 0
    PUSH CLR
    JMP ALWAYS, idle

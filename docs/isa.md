# Instruction set

Programmer reference for the 16-bit ISA. Bit encodings are locked in [`SPEC.md`](../SPEC.md) §4. Architecture context: [`architecture.md`](architecture.md). Assembler syntax: [`../tools/README.md`](../tools/README.md).

## Word format

```
15 13 12    8 7      0
 OPCODE  DELAY  OPERANDS
```

| Field | Bits | Meaning |
| --- | --- | --- |
| OPCODE | `[15:13]` | 8 opcodes |
| DELAY | `[12:8]` | Extra ticks after the action, 0..31 |
| OPERANDS | `[7:0]` | Opcode-specific |

`NOP` is `IRQ` with SET=0, CLR=0, IDX=0. Encoding `16'hE000`. `DELAY n` is the same opcode with DELAY=n.

Tick period = `CLK_DIV+1` system clocks.

## Opcodes and occupancy

| OPCODE | Mnemonic | Occupancy |
| --- | --- | --- |
| `000` | `JMP` | 1 tick + DELAY |
| `001` | `WAIT` | stall every `clk`, then DELAY ticks |
| `010` | `IN` | COUNT ticks + DELAY |
| `011` | `OUT` | COUNT ticks + DELAY |
| `100` | `PUSH` | 1 tick + DELAY |
| `101` | `PULL` | 1 tick + DELAY; blocking stall is extra |
| `110` | `SET` | 1 tick + DELAY |
| `111` | `IRQ` | 1 tick + DELAY |

After occupancy, PC advances. JMP may replace `PC+1` with an absolute address 0..31. PC wraps 31→0.

## JMP

Operands: `COND[7:5]`, `ADDR[4:0]`.

| COND | Name | Taken |
| ---: | --- | --- |
| 0 | ALWAYS | always |
| 1 | X_ZERO | `X==0`, no decrement |
| 2 | Y_ZERO | `Y==0`, no decrement |
| 3 | DJNZ_X | `X!=0`, then `X--` |
| 4 | PIN_HIGH | pin `JMP_PIN` high |
| 5 | PIN_LOW | pin `JMP_PIN` low |
| 6 | OSR_EMPTY | `OSR_EMPTY==1` |
| 7 | DJNZ_Y | `Y!=0`, then `Y--` |

Taken: `PC<=ADDR`. Not taken: `PC+1`. DELAY runs after the branch decision.

DJNZ order: test `!=0`; if true, decrement then jump; if false, fall through and leave the register at 0.

Counted loop, N times, N=1..32:

```
    SET X, 7
bit:
    IN UIO1, 1
    JMP DJNZ_X, bit
```

That is the UART RX bit loop in [`programs/uart_8n1_rx.asm`](../programs/uart_8n1_rx.asm). Body runs 8 times.

`JMP_PIN` resets to 0 (`uio_in[0]`). `SET JMP_PIN` writes it. PIN_HIGH / PIN_LOW use the WAIT pin map.

RX FIFO full is not a JMP condition. Read `STATUS.RX_FULL`.

## WAIT

Operands: `POL[7]`, `PIN_SEL[6:3]`, `RSV[2:0]`. Hardware ignores RSV.

| PIN_SEL | Source |
| ---: | --- |
| 0–7 | `uio_in[0..7]` |
| 8 | `PROTO_IN_0` |
| 9 | `PROTO_IN_1` |
| A–F | reserved, read as 0 |

```
    WAIT 1, UIO1          ; idle high
    WAIT 0, UIO1 DELAY 1  ; start bit, then one half-bit to mid-start
```

WAIT samples every `clk`, not only on divided ticks. An already-true pin completes without an extra stall beyond occupancy. There is no glitch filter beyond the 2-FF synchronizer.

## IN / OUT

COUNT 0 means 16. COUNT 17..31 saturates to 16.

IN: `ISR <= {ISR[14:0], sample}` (MSB-first fill).  
OUT: drive `OSR[15]`, then `OSR <= {OSR[14:0], 0}`.

| IN SRC | Meaning |
| --- | --- |
| 000 | UIO0 |
| 001 | UIO1 |
| 010 | UIO[Y] |
| 011 | PROTO0 |
| 100 | PROTO1 |
| 101 | UIO[X] |
| 110 / 111 | sample 0 |

| OUT DST | Meaning |
| --- | --- |
| 000 | UIO0 data |
| 001 | UIO1 data |
| 010 | UIO[Y] data |
| 011 | OE0 |
| 100 | OE[Y] |
| 101 | UIO[X] data |
| 110 | OE[X] |
| 111 | aliases 000 |

Data destinations do not change OE. OE destinations force the matching `uio_out` shadow bit to 0. After the last OUT bit, `OSR_EMPTY=1`. A successful PULL clears it.

### UART LSB-first versus hardware MSB-first

UART 8N1 sends LSB first. Hardware OUT shifts MSB first. TX words are therefore bit-reversed and placed in `OSR[15:8]`:

```
TX word = {rev8(byte), 8'h00}
```

Then `OUT UIO0, 8` emits UART bit 0 first.

RX is the reverse. The first UART bit lands in `ISR[7]` after eight `IN COUNT=1` steps. The low 8 bits of the RX FIFO word are bit-reversed relative to the UART byte.

SPI demos stay MSB-first on the wire. Host TX words are `{byte<<8}`.

### I2C OE bit

I2C is open-drain. A 0 bit pulls the line low. A 1 bit releases it. `OUT OE0` uses 1 = pull low, so host TX words are inverted:

```
TX word = {~byte, 8'h00}
    OUT OE0, 1
```

## PUSH / PULL

PUSH: `IF=1` skips when `ISR_FULL=0`. `CLR=1` clears ISR after a successful push. Full FIFO: ERR, no overwrite, PC still advances.

PULL: `BLK=1` stalls while TX is empty. Non-blocking empty: `OSR=0`, ERR, `OSR_EMPTY=1`.

```
loop:
    PULL BLOCK
    ...
    PUSH CLR
    JMP ALWAYS, loop
```

## SET

| DEST | Effect |
| ---: | --- |
| 000 | `uio_out[4:0] <= DATA` |
| 001 | `uio_oe[4:0] <= DATA`; force `uio_out[4:0] <= 0` |
| 010 | `uio_out[7:5] <= DATA[2:0]` |
| 011 | `uio_oe[7:5] <= DATA[2:0]`; force `uio_out[7:5] <= 0` |
| 100 | `X <= DATA` (5-bit, zero-extended) |
| 101 | `Y <= DATA` |
| 110 | `JMP_PIN <= DATA[3:0]` |
| 111 | poke one `uio_out` bit: index=`DATA[2:0]`, value=`DATA[3]` |

Issue `SET OE` before `SET` data if the data bits must survive. SPI demos use `SET POKE` for SCLK/CS so MOSI is not overwritten.

## IRQ

`CLR[7]`, `SET[6]`, `IDX[5:3]`. If both SET and CLR: CLR wins. Both 0: NOP.

| IDX | Event |
| ---: | --- |
| 0 | Soft IRQ sticky |
| 1 | ERR set/clear |
| 2 | Clear RX FIFO (SET ignored) |
| 3 | Clear TX FIFO (SET ignored) |
| 4 | Clear IRQ sticky (SET ignored) |
| 5–7 | Reserved NOP |

## Reserved encodings

| Encoding | Hardware behavior |
| --- | --- |
| WAIT PIN_SEL A–F | pin reads 0 |
| WAIT RSV ≠ 0 | ignored |
| IN SRC 110 / 111 | sample 0 |
| OUT DST 111 | same as UIO0 |
| IRQ IDX 5–7 | NOP |
| PUSH/PULL/IRQ RSV | ignored by current RTL; assembler should write 0 |

## Small listings

DJNZ loop: see UART RX above.

WAIT for a stretched I2C clock:

```
    WAIT 1, UIO1     ; SCL high, including after stretch
```

UART TX byte at one tick per bit, after OE and idle high:

```
    PULL BLOCK
    SET OUT_LO, 0    ; start
    OUT UIO0, 8
    SET OUT_LO, 1    ; stop
```

Full programs: [`../programs/`](../programs/). Host packing: [`programming.md`](programming.md).

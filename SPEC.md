# SPEC.md — Reprogrammable Protocol Emulator (8x4 ASIC)

Implementation source of truth for `tt_um_Henix212_proto_emu`. Contest constraints live in [`RULES.md`](RULES.md). Explanatory documents live under [`docs/`](docs/).

**Revision 0.6.** Encodings, sizes, pins, occupancy, and reset locks from 0.5 stay frozen. This revision aligns the `POP_RX` error payload with RTL and records the shipped demo images.

## Contents

1. [Overview](#1-overview)
2. [Pinout](#2-pinout-assignment-24-tiny-tapeout-pins)
3. [Internal architecture](#3-internal-architecture)
4. [ISA](#4-instruction-set-architecture-isa--16-bit)
5. [Host programming SPI](#5-host-programming-spi--24-bit-control-frame)
6. [Shipped programs](#6-shipped-programs-each--32-instructions)
7. [Verification plan](#7-verification-plan-key-judging-criterion)
8. [Assumptions](#8-open-questions--assumptions)
9. [Document history](#9-document-history)

---

## 1. Overview

This chip is a compact, deterministic sequencer. A host loads 16-bit microcode over a dedicated SPI. The core then bit-bangs pins. UART, SPI, I2C, and custom timings are programs. They are not hardcoded FSMs.

Flexibility is the contest criterion. Changing protocol means halt, reload IMEM, run.

```
 host SPI (ui_in)          protocol pins (uio)
        |                         ^
        v                         |
   2-FF sync ---- SPI slave       |
                    |             |
                    v             |
              IMEM 32x16     pin shadows + PINMODE
                    |             |
                    v             v
               sequencer --> shifter --> io_mux --> pads
                    |             ^
                    v             |
              TX/RX FIFO 4x16 ----+
```

**Sizing lock:**

- IMEM and FIFOs are flip-flop only. No IHP SRAM macros.
- Tiny Tapeout **8x4**.
- Clock target **50 MHz** (`info.yaml` `clock_hz: 50000000`). Contest rules allow about 60 MHz on the demo board. CMOS5L pad timing is not measured.
- Demo programs are separate images, each ≤ 32 instructions.

Related docs: [`docs/architecture.md`](docs/architecture.md), [`docs/isa.md`](docs/isa.md), [`docs/programming.md`](docs/programming.md), [`docs/verification.md`](docs/verification.md).

---

## 2. Pinout Assignment (24 Tiny Tapeout Pins)

Pin names match [`info.yaml`](info.yaml).

### Dedicated Inputs (`ui_in[7:0]`) — Control & Programming Interface

| Pin | Name | Function |
| --- | --- | --- |
| `ui_in[0]` | `PROG_CLK` | Slave SPI clock (asynchronous to `clk`; sampled in the `clk` domain) |
| `ui_in[1]` | `PROG_MOSI` | Slave SPI MOSI |
| `ui_in[2]` | `PROG_CS_N` | Active-low chip select for programming SPI |
| `ui_in[3]` | `CORE_RUN` | `1` = sequencer runs; `0` = halt / programming mode |
| `ui_in[4]` | `PROTO_IN_0` | Dedicated protocol input (e.g. UART RX / fast MISO) |
| `ui_in[5]` | `PROTO_IN_1` | Additional dedicated protocol input |
| `ui_in[7:6]` | `BANK_SEL[1:0]` | Reserved (bank / debug). Must be consumed in RTL. |

### Dedicated Outputs (`uo_out[7:0]`) — Status & Fast Outputs

| Pin | Name | Function |
| --- | --- | --- |
| `uo_out[0]` | `PROG_MISO` | Slave SPI MISO (status / RX pop / IMEM readback) |
| `uo_out[1]` | `IRQ_OUT` | Sticky IRQ to host, gated by `CTRL.IRQ_EN` |
| `uo_out[2]` | `BUSY` | `1` when `CORE_RUN == 1` and not in reset (stays high during `WAIT` / blocking `PULL`) |
| `uo_out[3]` | `ERR_FLAG` | Sticky error (FIFO overflow/underflow, illegal CMD, etc.) |
| `uo_out[7:4]` | `DEBUG_STATE[3:0]` | Live `PC[3:0]` |

### Bidirectional Pins (`uio[7:0]`) — Protocol Bus

| Pin | Name | Typical use |
| --- | --- | --- |
| `uio[0]` | `CH0` | UART TX / SPI MOSI / I2C SDA |
| `uio[1]` | `CH1` | UART RX / SPI MISO / I2C SCL |
| `uio[2]` | `CH2` | SPI SCLK |
| `uio[3]` | `CH3` | SPI CS_N |
| `uio[7:4]` | `CH4..CH7` | Auxiliary channels / second bus |

### Pin electrical mode (`PINMODE[7:0]`)

Each `uio[i]` is independently push-pull or open-drain.

| `PINMODE[i]` | Mode | Hardware rule |
| --- | --- | --- |
| `0` (reset) | Push-pull | `uio_oe[i]=1` drives `uio_out[i]` (0 or 1). `uio_oe[i]=0` = High-Z. |
| `1` | Open-drain | Hardware **forces pad `uio_out[i]=0`**. OE=1 pulls low; OE=0 = High-Z. External pull-up on the Pmod. |

I2C pins **must** set `PINMODE[i]=1`. If microcode writes the `uio_out` shadow to `1` while `PINMODE[i]=1`, the pad still sees `0`.

**OE is independent of data.** After reset, `uio_oe=0`. A later `OUT`/`SET` of `uio_out` does not appear on the pad until OE is set.

Pad mapping (locked):

```
uio_out_pad[i] = PINMODE[i] ? 1'b0 : uio_out_shadow[i]
uio_oe_pad[i]  = uio_oe_shadow[i]
```

---

## 3. Internal Architecture

### 3.1 Clock domains and divider

- **Single RTL clock:** every flop uses Tiny Tapeout `clk`. Do not use `posedge PROG_CLK`.
- Asynchronous inputs, each with a **2-FF synchronizer** into `clk`:
  - `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`
  - `CORE_RUN`, `BANK_SEL[1:0]`
  - `PROTO_IN_0`, `PROTO_IN_1`
  - `uio_in[7:0]`
- SPI Mode 0 is recovered by edge-detect on the synchronized `PROG_CLK`.
- Host constraint: `f_PROG_CLK <= f_clk / 4` (at 50 MHz → **≤ 12.5 MHz**).
- `PROG_MISO` is registered on `clk`.
- Divided tick: one instruction time unit every `(CLK_DIV + 1)` system clocks.
- A protocol bit cell is not automatically one tick. UART RX mid-bit sampling uses tick = half a bit period.
- Reset: `CLK_DIV = 16'h0000`.

### 3.2 Memory & FIFO Sizing (FF-only)

| Block | Depth × Width | Address / pointers | Notes |
| --- | --- | --- | --- |
| **IMEM** | **32 × 16-bit** | **5-bit** `PC` (`0..31`) | Writable only when `CORE_RUN == 0` |
| **TX_FIFO** | **4 × 16-bit** | 2-bit ptr + flags | Host `PUSH_TX`; `PULL` consumes |
| **RX_FIFO** | **4 × 16-bit** | 2-bit ptr + flags | `PUSH` produces; host `POP_RX` |

IMEM stays **32 words** until a real demo listing exceeds that budget.

#### Flip-flop budget estimate (storage only)

| Structure | Formula | ≈ FFs |
| --- | ---: | ---: |
| IMEM data | `32 × 16` | **512** |
| TX FIFO data | `4 × 16` | **64** |
| RX FIFO data | `4 × 16` | **64** |
| TX pointers + flags | | **~6** |
| RX pointers + flags | | **~6** |
| **IMEM + FIFOs subtotal** | | **≈ 652 FF** |

This is a first-order estimate, not a P&R result. Mapped IHP area is unknown until GDS.

### 3.3 Sequencer Registers

| Register | Width | Reset | Role |
| --- | ---: | --- | --- |
| `PC` | **5** | `0` | Instruction address; wraps `31 → 0` |
| `OSR` | **16** | `0` | Output shift register |
| `ISR` | **16** | `0` | Input shift register |
| `X` | **16** | `0` | Scratch / `DJNZ_X` |
| `Y` | **16** | `0` | Scratch / `DJNZ_Y` |
| `CLK_DIV` | **16** | `0` | Tick divider |
| `IMEM_PTR` | **5** | `0` | Auto-inc SPI IMEM pointer |
| `JMP_PIN` | **4** | `0` | Pin index for `JMP PIN_HIGH` / `PIN_LOW` |
| `OSR_EMPTY` | **1** | `1` | Set after reset or after `OUT` finishes; cleared by successful `PULL` |
| `ISR_FULL` | **1** | `0` | Set when cumulative `IN` bits reach 16 |
| `ISR_COUNT` | **5** | `0` | Running `IN` bit count toward `ISR_FULL` |
| `PINMODE` | **8** | `0` | Push-pull / open-drain |
| `uio_out` shadow | **8** | `0` | Requested push-pull data |
| `uio_oe` shadow | **8** | `0` | Per-pin output enable |
| `CTRL` | 8 | `0` | Enables and sticky clears |
| `STATUS` | 8 | see §5.6 | FIFO flags, IRQ, ERR |

`SET X` / `SET Y` load a 5-bit immediate. Full 16-bit preload uses `WRITE_X` / `WRITE_Y` while halted.

### 3.4 Execution model and instruction occupancy

1. Synchronized `CORE_RUN == 0`: sequencer halted; SPI may write IMEM and config.
2. Synchronized `CORE_RUN == 1`: fetch and execute `IMEM[PC]`.
3. **Occupancy (locked):**
   - `SET` / `JMP` / `IRQ` / `PUSH` / `PULL` / `NOP`: 1 action tick, then `DELAY`.
   - `IN` / `OUT`: COUNT action ticks, then `DELAY`.
   - `WAIT`: stall every `clk` until the pin matches; then `DELAY` ticks.
   - Blocking `PULL` stall does not count toward `DELAY`. `DELAY` starts after the pop.
4. After action + `DELAY`, `PC` advances (`PC+1` or jump target).
5. `PC` wraps `31 → 0`. Jump targets are absolute `0..31`.
6. `DELAY = instr[12:8]`, range `0..31`.

### 3.5 Host load / reload sequence (locked)

After select, cold power-up, or Tiny Tapeout reselection:

1. Drive `CORE_RUN = 0`. Pulse `rst_n`.
2. Dummy 24-bit frame of all zeros. First MISO response is `0`.
3. Optional `STATUS` / `READ_REG` (responses lag one frame).
4. `SET_IMEM_PTR` with `DATA[4:0] = 0`.
5. **32** × `WRITE_IMEM`. Unused slots = NOP `16'hE000`. `rst_n` does not clear IMEM.
6. `WRITE_CLK_DIV`. Optional `WRITE_X`, `WRITE_Y`, `WRITE_PINMODE`, `WRITE_CTRL`.
7. Optional `PUSH_TX`.
8. Drive `CORE_RUN = 1`.
9. Runtime: `PUSH_TX`, `POP_RX`, `STATUS`, `READ_*`, `WRITE_CTRL`. Config writes require `CORE_RUN = 0`.
10. New protocol: `CORE_RUN = 0`, then repeat from step 4 (or from step 1 after reset).

Deselect / power-down loses all state, including IMEM. Repeat the full sequence after reselection.

Recommended: halt, then `SOFT_RESET`. If `SOFT_RESET` runs while `CORE_RUN=1`, pads go Hi-Z and execution resumes at `PC=0` with preserved IMEM.

---

## 4. Instruction Set Architecture (ISA — 16-bit)

### 4.1 Common instruction layout

```
15 14 13 12 11 10  9  8  7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
| OPCODE |    DELAY     |      OPERANDS         |
| [15:13]|    [12:8]    |        [7:0]          |
+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
```

| Field | Bits | Meaning |
| --- | --- | --- |
| `OPCODE` | `[15:13]` | One of 8 opcodes |
| `DELAY` | `[12:8]` | Extra divided ticks after the action (`0..31`) |
| `OPERANDS` | `[7:0]` | Opcode-specific |

**NOP (locked):** `IRQ` with `SET=0`, `CLR=0`, `IDX=0`. Encoding `16'hE000` for `DELAY=0`. `DELAY n` is the same encoding with `DELAY=n`.

### 4.2 Opcode map

| `OPCODE[15:13]` | Mnemonic | Summary |
| --- | --- | --- |
| `3'b000` | `JMP` | Conditional absolute jump / `DJNZ` |
| `3'b001` | `WAIT` | Stall until pin == polarity (sampled every `clk`) |
| `3'b010` | `IN` | Sample bits into `ISR` |
| `3'b011` | `OUT` | Shift bits from `OSR` to pins / OE |
| `3'b100` | `PUSH` | Push `ISR` → `RX_FIFO` |
| `3'b101` | `PULL` | Pull `TX_FIFO` → `OSR` |
| `3'b110` | `SET` | Immediate set pins / OE / `X` / `Y` / `JMP_PIN` |
| `3'b111` | `IRQ` | Soft IRQ / sticky clear / NOP |

### 4.3 `JMP` — `OPCODE = 3'b000`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|  COND  |     ADDR     |
|  [7:5] |     [4:0]    |
+--+--+--+--+--+--+--+--+
```

| COND | Name | Taken when | Side effect if taken |
| --- | --- | --- | --- |
| `000` | `ALWAYS` | Always | none |
| `001` | `X_ZERO` | `X == 0` | none |
| `010` | `Y_ZERO` | `Y == 0` | none |
| `011` | `DJNZ_X` | `X != 0` | `X <= X - 1` |
| `100` | `PIN_HIGH` | pin `JMP_PIN` == 1 | none |
| `101` | `PIN_LOW` | pin `JMP_PIN` == 0 | none |
| `110` | `OSR_EMPTY` | `OSR_EMPTY == 1` | none |
| `111` | `DJNZ_Y` | `Y != 0` | `Y <= Y - 1` |

`RX_FIFO` full is not a JMP condition.

**DJNZ order (locked):** test `!= 0`; if true, decrement then jump; if false, `PC+1` and do not decrement.

**JMP_PIN map:** same as `WAIT.PIN_SEL`. Reset `JMP_PIN = 0`. Written by `SET DEST=JMP_PIN`.

Bottom-tested loop:

```
SET X, N-1
body:
  ...
  JMP DJNZ_X, body
```

Runs the body N times for N in 1..32.

### 4.4 `WAIT` — `OPCODE = 3'b001`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|POL|   PIN_SEL   | RSV |
| [7]|    [6:3]    |[2:0]|
+--+--+--+--+--+--+--+--+
```

| PIN_SEL | Source |
| ---: | --- |
| `0`–`7` | synchronized `uio_in[0..7]` |
| `8` | `PROTO_IN_0` |
| `9` | `PROTO_IN_1` |
| `A`–`F` | reserved, read as 0 |

Stall while sampled pin ≠ POL. Sample every `clk`. Then DELAY ticks. Then `PC+1`. RSV is ignored by hardware.

### 4.5 `IN` — `OPCODE = 3'b010`

COUNT `0` means 16. COUNT `17..31` saturates to 16.

| SRC | Meaning |
| --- | --- |
| `000` | `uio_in[0]` |
| `001` | `uio_in[1]` |
| `010` | `uio_in[Y[2:0]]` |
| `011` | `PROTO_IN_0` |
| `100` | `PROTO_IN_1` |
| `101` | `uio_in[X[2:0]]` |
| `110`/`111` | sample 0 |

Shift (locked): `ISR <= {ISR[14:0], sample}`.

`ISR_FULL`: add effective COUNT to `ISR_COUNT`. When ≥16, set `ISR_FULL` and subtract 16. If the add would exceed 31, clamp to 16 and set `ISR_FULL`. Cleared by successful `PUSH` with `CLR`, IRQ clear-RX, or reset.

### 4.6 `OUT` — `OPCODE = 3'b011`

COUNT `0` means 16. COUNT `17..31` saturates to 16.

| DST | Meaning |
| --- | --- |
| `000` | `uio_out[0]` from OSR MSB; OE unchanged |
| `001` | `uio_out[1]` |
| `010` | `uio_out[Y[2:0]]` |
| `011` | `uio_oe[0]`; force that out shadow bit to 0 |
| `100` | `uio_oe[Y[2:0]]`; force out shadow 0 |
| `101` | `uio_out[X[2:0]]` |
| `110` | `uio_oe[X[2:0]]`; force out shadow 0 |
| `111` | reserved, same as `000` |

Each tick outputs `OSR[15]`, then `OSR <= {OSR[14:0], 1'b0}`. Data destinations do not set OE. After the last bit: `OSR_EMPTY = 1`.

### 4.7 `PUSH` — `OPCODE = 3'b100`

`IF[7]`, `CLR[6]`, RSV must be 0.

- Success: write ISR to RX FIFO.
- `IF=1` and `ISR_FULL=0`: skip, no ERR.
- FIFO full: `ERR_FLAG`, no overwrite, PC still advances after DELAY.

### 4.8 `PULL` — `OPCODE = 3'b101`

`BLK[7]`. RSV must be 0.

- Success: `OSR <=` popped word; `OSR_EMPTY <= 0`.
- Non-blocking empty: `OSR <= 0`, ERR, `OSR_EMPTY <= 1`.
- Blocking empty: stall until host push. DELAY starts after the pop.

### 4.9 `SET` — `OPCODE = 3'b110`

| DEST | Effect of `DATA[4:0]` |
| --- | --- |
| `000` | `uio_out[4:0] <= DATA` |
| `001` | `uio_oe[4:0] <= DATA`; force `uio_out[4:0] <= 0` |
| `010` | `uio_out[7:5] <= DATA[2:0]` |
| `011` | `uio_oe[7:5] <= DATA[2:0]`; force `uio_out[7:5] <= 0` |
| `100` | `X <= {11'b0, DATA}` |
| `101` | `Y <= {11'b0, DATA}` |
| `110` | `JMP_PIN <= DATA[3:0]` |
| `111` | poke: index=`DATA[2:0]`, value=`DATA[3]`; OE unchanged |

`SET OE` zeros the matching data shadows. Issue OE before later data writes if those bits must survive.

### 4.10 `IRQ` — `OPCODE = 3'b111`

| IDX | Event |
| --- | --- |
| `000` | Soft IRQ sticky |
| `001` | `ERR_FLAG` set/clear |
| `010` | Clear RX FIFO; SET ignored |
| `011` | Clear TX FIFO; SET ignored |
| `100` | Clear IRQ sticky; SET ignored |
| `101`–`111` | Reserved NOP |

If both SET and CLR: CLR wins. Both 0: NOP.

---

## 5. Host Programming SPI — 24-bit Control Frame

### 5.1 Physical layer

| Parameter | Value |
| --- | --- |
| Role | Slave |
| Pins | `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`, `PROG_MISO` |
| RTL clock | `clk` only; SPI pins synchronized with 2 FF |
| Mode | SPI Mode 0, CPOL=0, CPHA=0 |
| Bit order | MSB first |
| Frame length | 24 bits while `PROG_CS_N` is low |
| Max `PROG_CLK` | `f_clk / 4` |

If `CS_N` rises before 24 bits, the partial frame is discarded.

### 5.2 Frame format

```
23          20 19    16 15              0
+-------------+--------+----------------+
|     CMD     |  ADDR  |      DATA      |
+-------------+--------+----------------+
```

### 5.3 Addressing 32 IMEM words with a 4-bit ADDR

Locked solution: 5-bit auto-increment `IMEM_PTR`. `ADDR` is ignored on IMEM commands.

| Mechanism | Behavior |
| --- | --- |
| `SET_IMEM_PTR` | `IMEM_PTR <= DATA[4:0]` |
| `WRITE_IMEM` | write, then increment, wrap 31→0 |
| `READ_IMEM` | capture word for next-frame response, then increment |

### 5.4 CMD opcodes

| CMD | Name | CORE_RUN | Action | Next-frame RESP_DATA on success |
| --- | --- | --- | --- | --- |
| `0` | STATUS | any | no change | `{8'b0, STATUS}` |
| `1` | WRITE_IMEM | must be 0 | write, inc ptr | echo DATA |
| `2` | READ_IMEM | any | read, inc ptr | IMEM word |
| `3` | SET_IMEM_PTR | must be 0 | set ptr | `{11'b0, IMEM_PTR}` |
| `4` | WRITE_CLK_DIV | must be 0 | set divider | echo DATA |
| `5` | PUSH_TX | any | push DATA | `{8'b0, STATUS}` |
| `6` | POP_RX | any | pop RX | popped word |
| `7` | WRITE_CTRL | any | CTRL <= DATA[7:0] | `{8'b0, CTRL}` |
| `8` | READ_REG | any | ADDR selects register | register value |
| `9` | SOFT_RESET | any | clear if DATA==`0xA5A5` | `{8'b0, STATUS}` |
| `A` | WRITE_X | must be 0 | X <= DATA | echo DATA |
| `B` | WRITE_Y | must be 0 | Y <= DATA | echo DATA |
| `C` | WRITE_PINMODE | must be 0 | PINMODE <= DATA[7:0] | `{8'b0, PINMODE}` |
| `D`–`F` | reserved | — | ERR | `{8'b0, STATUS}` |

On any error, §5.5 applies: `RESP_CODE=0xF`, `RESP_DATA={8'b0, STATUS}`. That includes empty `POP_RX`. Rev 0.5 §5.4 listed `16'h0000` for that case. RTL and the cocotb error path return STATUS.

#### READ_REG ADDR map

| ADDR | Register | RESP_DATA |
| ---: | --- | --- |
| `0` | STATUS | `{8'b0, STATUS}` |
| `1` | CTRL | `{8'b0, CTRL}` |
| `2` | CLK_DIV | full |
| `3` | IMEM_PTR | `{11'b0, IMEM_PTR}` |
| `4` | PC | `{11'b0, PC}` |
| `5` | X | full |
| `6` | Y | full |
| `7` | OSR | full |
| `8` | ISR | full |
| `9` | PINMODE | `{8'b0, PINMODE}` |
| other | reserved | `16'h0000` + ERR |

### 5.5 MISO return timing (locked)

1. During frame N, slave shifts out the response prepared at the end of frame N−1, or `0` after reset.
2. Response layout: `[23:20] RESP_CODE | [19:16] RESP_ADDR | [15:0] RESP_DATA`.
3. After `CS_N` rise of frame N, slave commits command N.

- Success: `RESP_CODE` echoes CMD, `RESP_ADDR` echoes ADDR.
- Error: `RESP_CODE = 4'hF`, `RESP_DATA = {8'b0, STATUS}`.

### 5.6 STATUS and CTRL

**STATUS[7:0]:**

| Bit | Name |
| ---: | --- |
| 0 | TX_EMPTY |
| 1 | TX_FULL |
| 2 | RX_EMPTY |
| 3 | RX_FULL |
| 4 | BUSY |
| 5 | IRQ sticky, before IRQ_EN |
| 6 | ERR |
| 7 | RUNNING, synchronized CORE_RUN |

**CTRL[7:0], reset 0:**

| Bit | Name |
| ---: | --- |
| 0 | IRQ_EN |
| 1 | ERR_IRQ_EN |
| 2 | FIFO_IRQ_EN |
| 3 | CLR_ERR, write-1-clear, self-clears |
| 4 | CLR_IRQ, write-1-clear, self-clears |
| 5–7 | RSV, write 0, read 0 |

`IRQ_OUT` pad = IRQ sticky AND `CTRL.IRQ_EN`.

### 5.7 Soft reset and power-on / rst_n

**Hard reset (`rst_n=0`):** listed flops reach the known state. IMEM is **not** cleared.

| State | Reset value |
| --- | --- |
| PC, IMEM_PTR | 0 |
| OSR, ISR, X, Y, CLK_DIV | 0 |
| CTRL | 0 |
| FIFOs | empty |
| IRQ sticky, ERR_FLAG | 0 |
| BUSY | 0 |
| JMP_PIN | 0 |
| OSR_EMPTY | 1 |
| ISR_FULL, ISR_COUNT | 0 |
| PINMODE, uio_oe, uio_out | 0 |
| SPI shifter | idle, MISO response 0 |
| IMEM | not cleared by rst_n |

**SOFT_RESET (`DATA=16'hA5A5`):** clears PC, OSR, ISR, X, Y, FIFOs, IRQ/ERR, IMEM_PTR, JMP_PIN, OSR_EMPTY(=1), ISR_FULL/COUNT, PINMODE, OE and out shadows. Does **not** clear IMEM. Does **not** clear `CLK_DIV`. Wrong magic sets ERR and does not clear.

**Deselect / power-down:** all state including IMEM is lost.

---

## 6. Shipped programs (each ≤ 32 instructions)

These are separate IMEM images in [`programs/`](programs/). Switching protocol means halt + reload. Combined UART TX+RX remains allowed by Q6 and is not shipped.

Timing reminder: one IN/OUT bit takes one tick. Mid-bit RX sampling needs tick = half a bit period.

| File | Role | Instructions | CLK_DIV default | PINMODE |
| --- | --- | ---: | ---: | ---: |
| `uart_8n1.asm` | UART 8N1 TX | 7 | 433 (115200 at 50 MHz) | 0 |
| `uart_8n1_rx.asm` | UART 8N1 RX | 8 | 216 (half-bit 115200) | 0 |
| `spi_master_mode0.asm` | SPI master mode 0 | 14 | 3 | 0 |
| `spi_master_mode1.asm` | SPI master mode 1 | 14 | 3 | 0 |
| `spi_master_mode2.asm` | SPI master mode 2 | 14 | 3 | 0 |
| `spi_master_mode3.asm` | SPI master mode 3 | 14 | 3 | 0 |
| `i2c_master_od.asm` | I2C master write + stretch | 32 | 7 | `0x03` |
| `blink_custom.asm` | Non-serial pin pattern | 11 | 49 | 0 |

### 6.1 UART 8N1 — separate TX and RX images

TX (`uart_8n1.asm`): tick = 1 bit. `PULL`, start bit, `OUT COUNT=8`, stop bit. Host TX word `{rev8(byte)<<8}` so the wire is LSB-first.

RX (`uart_8n1_rx.asm`): tick = half bit. `WAIT` idle high, `WAIT` start low, mid-bit `IN` + `DJNZ`, `PUSH`, `WAIT` stop.

### 6.2 SPI master — four mode images

Pins: MOSI `uio[0]`, MISO `uio[1]`, SCLK `uio[2]`, CS_N `uio[3]`. Push-pull. SCLK/CS use `SET POKE` so MOSI is not overwritten. Host TX word `{byte<<8}`. RX ISR is MSB-first.

### 6.3 I2C master open-drain — write image

`PINMODE=0x03`. Microcode drives OE only. START, 7-bit address + W, ACK sample, data byte, ACK sample, STOP. `WAIT` SCL high for stretch. Host TX words are inverted (`{~byte<<8}`) because OUT OE uses 1 = pull low. The shipped image does not implement I2C read, NACK IRQ, or repeated START.

### 6.4 `blink_custom`

Push-pull `uio[7:0]`. Alternating patterns with long DELAY. Not UART, SPI, or I2C.

If a listing exceeds 32 words, raise IMEM size in this SPEC **before** RTL. Do not silently add SRAM.

---

## 7. Verification Plan (Key Judging Criterion)

1. **Golden model** [`sim/golden_model.py`](sim/golden_model.py): cycle-accurate ISA + SPI, occupancy, DJNZ, WAIT on clk, PINMODE clamp, OE vs data, one-frame MISO lag.
2. **cocotb:**
   - [`test/test_prog_spi.py`](test/test_prog_spi.py): 24-bit Mode 0, load sequence, dummy frame, IMEM fill, lag, `PROG_CLK` slower than `clk/4`.
   - [`test/test_uart.py`](test/test_uart.py): TX at 115200 and 1 Mbaud; RX at 1 Mbaud with the RX image.
   - [`test/test_spi.py`](test/test_spi.py): four reloaded SPI master modes.
   - [`test/test_i2c.py`](test/test_i2c.py): START/addr/ACK/STOP, stretch, OD pads never drive 1.
   - Reset, SOFT_RESET, reload after simulated power-down.
3. **Formal:** OD safety; FIFO no silent overwrite. Local proof used Yosys SAT. SymbiYosys jobs are in `test/formal/*.sby`.

Measured results and open boxes: [`docs/verification.md`](docs/verification.md).

---

## 8. Open Questions / Assumptions

Resolved and locked: IMEM not cleared on `rst_n`; `SOFT_RESET` preserves `CLK_DIV` but clears pads/`PINMODE`; `JMP_PIN` via `SET`; indexed pins via `X`/`Y`; `OSR_EMPTY` sticky; one-frame SPI lag; `ADDR` ignored on IMEM CMDs; NOP encoding; `BUSY` high whenever `CORE_RUN`; 16-bit datapaths; `DJNZ_X`/`DJNZ_Y`; `WAIT` on `clk`; `PINMODE`; SPI oversampled on `clk`; load sequence §3.5; 32-word IMEM; FF-only storage; occupancy; 2-FF sync; COUNT saturate; OE independent of data.

| ID | Topic | Locked choice | Note |
| --- | --- | --- | --- |
| Q1 | ISR_COUNT on wrap | Subtract 16 when ≥16 | Clamp if add would exceed 31 |
| Q2 | IRQ_EN vs sticky | Sticky sets even if pad gated | Pad follows sticky & IRQ_EN |
| Q3 | SET single-pin OE | Only affects uio_out shadow | Use OE destinations for OD |
| Q4 | Concurrent SPI vs run | FIFO OK while running | IMEM/PINMODE write refused |
| Q5 | IMEM size | Stay at 32 until a listing exceeds 32 | Then revise SPEC before RTL |
| Q6 | UART combined TX+RX | Allowed; tick = half bit | Shipped demos are TX-only and RX-only |

---

## 9. Document history

| Rev | Change |
| --- | --- |
| 0.1 | Initial architecture sketch |
| 0.2 | Bit-level lock: 32×16 IMEM, 4×16 FIFOs, ISA maps, 24-bit SPI + IMEM_PTR |
| 0.3 | ASCII diagrams; lock NOP/BUSY/OSR_EMPTY/ISR_FULL; SPI response fields |
| 0.4 | DJNZ, WAIT on clk, PINMODE, pin reset, SPI CDC, load sequence, ≤32-word demos |
| 0.5 | Occupancy, half-bit UART ticks, input sync, OE vs data, COUNT saturate, dummy SPI frame, short-CS abort |
| **0.6** | Documentation pass. POP_RX error payload aligned to §5.5/RTL STATUS. §6 lists shipped images. Combined UART remains optional and unshipped. |

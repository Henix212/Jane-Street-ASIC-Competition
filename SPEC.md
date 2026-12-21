# SPEC.md — Reprogrammable Protocol Emulator (8x4 ASIC)

## 1. Overview

The goal is to design a deterministic hardware execution engine (inspired by RP2040 PIO blocks) capable of emulating standard serial protocols (**UART, SPI, I2C**) as well as custom protocols with single-clock-cycle precision.

The architecture relies on an **ultra-compact sequencer core** executing microcode loaded externally via a dedicated configuration SPI.

**Sizing lock (this revision):**

- Instruction memory and FIFOs are **flip-flop based only** (no IHP SRAM macros).
- Target die: Tiny Tapeout **8x4** tiles (~1.0 mm²).
- System clock target: **50 MHz** (`info.yaml` `clock_hz: 50000000`). Contest rules allow up to ~60 MHz on the demo board.

---

## 2. Pinout Assignment (24 Tiny Tapeout Pins)

### Dedicated Inputs (`ui_in[7:0]`) — Control & Programming Interface

| Pin | Name | Function |
| --- | --- | --- |
| `ui_in[0]` | `PROG_CLK` | Slave SPI clock (programming / host control) |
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
| `uo_out[1]` | `IRQ_OUT` | Sticky IRQ to host (FIFO / protocol / software IRQ) |
| `uo_out[2]` | `BUSY` | `1` when `CORE_RUN == 1` and not in reset (stays high during `WAIT` / blocking `PULL`) |
| `uo_out[3]` | `ERR_FLAG` | Sticky error (FIFO overflow/underflow, illegal CMD, etc.) |
| `uo_out[7:4]` | `DEBUG_STATE[3:0]` | Live `PC[3:0]` (lower nibble of 5-bit PC) |

### Bidirectional Pins (`uio[7:0]`) — Protocol Bus

| Pin | Name | Typical use |
| --- | --- | --- |
| `uio[0]` | `CH0` | UART TX / SPI MOSI / I2C SDA |
| `uio[1]` | `CH1` | UART RX / SPI MISO / I2C SCL |
| `uio[2]` | `CH2` | SPI SCLK |
| `uio[3]` | `CH3` | SPI CS_N |
| `uio[7:4]` | `CH4..CH7` | Auxiliary channels / second bus |

**Open-drain rule (I2C / wired-AND):** never drive `uio_out[i] = 1'b1`. Keep `uio_out[i] = 1'b0` and drive the line only by asserting `uio_oe[i]` (OE=1 pulls low; OE=0 = High-Z, external pull-up on Pmod).

---

## 3. Internal Architecture

### 3.1 Clock and Divider

- System clock: `clk` (target 50 MHz).
- `CLK_DIV[15:0]`: programmable integer divider.
- **Divided tick:** one instruction time unit / bit-time tick occurs every `(CLK_DIV + 1)` system clocks.
- `DELAY` fields and bit shifts advance on divided ticks (not raw `clk`), unless noted otherwise.
- Reset value: `CLK_DIV = 16'h0000` → tick every 1 system clock.

### 3.2 Memory & FIFO Sizing (FF-only)

| Block | Depth × Width | Address / pointers | Notes |
| --- | --- | --- | --- |
| **IMEM** | **32 × 16-bit** | **5-bit** address / `PC` (`0..31`) | Writable only when `CORE_RUN == 0` |
| **TX_FIFO** | **4 × 16-bit** | 2-bit write/read ptr + `full` / `empty` | Host pushes; `PULL` consumes |
| **RX_FIFO** | **4 × 16-bit** | 2-bit write/read ptr + `full` / `empty` | `PUSH` produces; host pops |

#### Flip-flop budget estimate (storage only)

| Structure | Formula | ≈ FFs |
| --- | ---: | ---: |
| IMEM data | `32 × 16` | **512** |
| TX FIFO data | `4 × 16` | **64** |
| RX FIFO data | `4 × 16` | **64** |
| TX pointers + flags | `2 + 2 + full + empty` | **~6** |
| RX pointers + flags | `2 + 2 + full + empty` | **~6** |
| **IMEM + FIFOs subtotal** |  | **≈ 652 FF** |

Rough cell check vs 8x4 (~1K logic cells/tile → ~32K cells total): **~650 FF for program+FIFO storage is well inside budget**, leaving headroom for sequencer, SPI slave, pin mux, and CTS/routing overhead. (Exact mapped cells depend on the IHP FF cell; treat this as a first-order sanity check, not a P&R result.)

### 3.3 Sequencer Registers

| Register | Width | Reset | Role |
| --- | ---: | --- | --- |
| `PC` | **5** | `0` | Instruction address; wraps `31 → 0` |
| `OSR` | **16** | `0` | Output shift register (TX serialization) |
| `ISR` | **16** | `0` | Input shift register (RX deserialization) |
| `X` | **16** | `0` | Scratch / loop counter |
| `Y` | **16** | `0` | Scratch / loop counter |
| `CLK_DIV` | **16** | `0` | Tick divider |
| `IMEM_PTR` | **5** | `0` | Auto-inc pointer for SPI IMEM access |
| `JMP_PIN` | **4** | `0` | Pin index for `JMP PIN_HIGH` / `PIN_LOW` (same map as `WAIT.PIN_SEL`) |
| `OSR_EMPTY` | **1** | `1` | Sticky: set after an `OUT` finishes; cleared by successful `PULL` |
| `ISR_FULL` | **1** | `0` | Sticky: set when cumulative `IN` bits since last clear reach 16; cleared by successful `PUSH` with `CLR`, or `IRQ` clear-RX, or hard/soft reset |
| `CTRL` | 8 | `0` | Soft enables / IRQ enables / sticky clears (see §5.6) |
| `STATUS` | 8 | see §5.6 | FIFO flags, IRQ, ERR (read-only via SPI) |

**Width change vs earlier draft:** OSR/ISR/FIFOs are **16-bit** (was 32-bit) to match the FF budget and the 16-bit SPI `DATA` field.

### 3.4 Execution model

1. While `CORE_RUN == 0`: sequencer halted; SPI may write IMEM / FIFOs / control regs.
2. While `CORE_RUN == 1`: each instruction at `IMEM[PC]` is fetched and executed.
3. After the instruction’s primary action completes, the core waits **`DELAY`** extra **divided ticks** (`DELAY = instr[12:8]`, range `0..31`).
4. Then `PC` advances as defined by the opcode (`PC+1` or jump target).
5. **`PC` wrap:** unsigned 5-bit; `PC + 1` after address `31` wraps to `0`. Jump targets are also 5-bit absolute addresses (`0..31`).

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
| `OPCODE` | `[15:13]` | One of 8 opcodes (`3'b000` .. `3'b111`) |
| `DELAY` | `[12:8]` | Extra divided ticks to wait **after** the instruction action (`0..31`) |
| `OPERANDS` | `[7:0]` | Opcode-specific |

**Software NOP (locked):** `IRQ` with `SET=0`, `CLR=0`, `IDX=0`, `RSV=0`, plus any `DELAY`. Assembler mnemonic: `NOP` / `DELAY n`.

### 4.2 Opcode map

| `OPCODE[15:13]` | Mnemonic | Summary |
| --- | --- | --- |
| `3'b000` | `JMP` | Conditional absolute jump |
| `3'b001` | `WAIT` | Stall until pin == polarity |
| `3'b010` | `IN` | Sample bits into `ISR` |
| `3'b011` | `OUT` | Shift bits from `OSR` to pins / OE |
| `3'b100` | `PUSH` | Push `ISR` → `RX_FIFO` |
| `3'b101` | `PULL` | Pull `TX_FIFO` → `OSR` |
| `3'b110` | `SET` | Immediate set pins / OE / `X` / `Y` / `JMP_PIN` |
| `3'b111` | `IRQ` | Set/clear software IRQ / clear sticky flags / NOP |

---

### 4.3 `JMP` — `OPCODE = 3'b000`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|  COND  |     ADDR     |
|  [7:5] |     [4:0]    |
+--+--+--+--+--+--+--+--+
```

| Field | Bits | Encoding |
| --- | --- | --- |
| `COND` | `[7:5]` | Condition code (table below) |
| `ADDR` | `[4:0]` | Absolute jump target (`0..31`) |

| `COND` | Name | Taken when |
| --- | --- | --- |
| `3'b000` | `ALWAYS` | Always |
| `3'b001` | `X_ZERO` | `X == 0` |
| `3'b010` | `Y_ZERO` | `Y == 0` |
| `3'b011` | `X_NONZERO` | `X != 0` |
| `3'b100` | `PIN_HIGH` | Pin selected by `JMP_PIN` == 1 |
| `3'b101` | `PIN_LOW` | Pin selected by `JMP_PIN` == 0 |
| `3'b110` | `OSR_EMPTY` | `OSR_EMPTY == 1` |
| `3'b111` | `RX_FULL` | `RX_FIFO` full |

**`JMP_PIN` map:** identical to `WAIT.PIN_SEL` (§4.4). Reset `JMP_PIN = 0` → `uio_in[0]`. Written by `SET DEST=JMP_PIN` (§4.9).

- Condition true: `PC <= ADDR`
- Condition false: `PC <= PC + 1` (wrap)
- `DELAY` applies after the branch decision

---

### 4.4 `WAIT` — `OPCODE = 3'b001`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|POL|   PIN_SEL   | RSV |
| [7]|    [6:3]    |[2:0]|
+--+--+--+--+--+--+--+--+
```

| Field | Bits | Encoding |
| --- | --- | --- |
| `POL` | `[7]` | `0` = wait until pin == 0; `1` = wait until pin == 1 |
| `PIN_SEL` | `[6:3]` | Pin index (table below) |
| `RSV` | `[2:0]` | Must be `3'b000`; HW ignores if nonzero |

| `PIN_SEL` | Source |
| ---: | --- |
| `4'h0`–`4'h7` | `uio_in[0]`–`uio_in[7]` |
| `4'h8` | `ui_in[4]` (`PROTO_IN_0`) |
| `4'h9` | `ui_in[5]` (`PROTO_IN_1`) |
| `4'hA`–`4'hF` | Reserved → read as `0` |

Behavior: stall until sampled pin equals `POL`. Then apply `DELAY`, then `PC <= PC + 1`.

---

### 4.5 `IN` — `OPCODE = 3'b010`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|  SRC  |     COUNT     |
| [7:5] |     [4:0]     |
+--+--+--+--+--+--+--+--+
```

| Field | Bits | Encoding |
| --- | --- | --- |
| `SRC` | `[7:5]` | Input source select |
| `COUNT` | `[4:0]` | Bits to shift in; **`0` means 16** |

| `SRC` | Meaning |
| --- | --- |
| `3'b000` | `uio_in[0]` |
| `3'b001` | `uio_in[1]` |
| `3'b010` | `uio_in[Y[2:0]]` |
| `3'b011` | `PROTO_IN_0` (`ui_in[4]`) |
| `3'b100` | `PROTO_IN_1` (`ui_in[5]`) |
| `3'b101` | `uio_in[X[2:0]]` |
| `3'b110` | Reserved → sample `0` |
| `3'b111` | Reserved → sample `0` |

**Shift direction (locked):** MSB-first into `ISR`: each bit does `ISR <= {ISR[14:0], sample}`.

Each bit takes one divided tick (plus final `DELAY` after all bits).

**`ISR_FULL`:** maintain a 5-bit `ISR_COUNT` (reset 0). Each `IN` adds `COUNT` (or 16 if COUNT==0). When `ISR_COUNT >= 16`, set `ISR_FULL` and `ISR_COUNT <= ISR_COUNT - 16` (saturate handling: if add would exceed 31, clamp to 16 and set flag). Cleared as in §3.3.

---

### 4.6 `OUT` — `OPCODE = 3'b011`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|  DST  |     COUNT     |
| [7:5] |     [4:0]     |
+--+--+--+--+--+--+--+--+
```

| Field | Bits | Encoding |
| --- | --- | --- |
| `DST` | `[7:5]` | Destination |
| `COUNT` | `[4:0]` | Bits to shift out; **`0` means 16** |

| `DST` | Meaning |
| --- | --- |
| `3'b000` | Drive `uio_out[0]` from OSR MSB; `uio_oe[0]` unchanged |
| `3'b001` | Drive `uio_out[1]` from OSR MSB; `uio_oe[1]` unchanged |
| `3'b010` | Drive `uio_out[Y[2:0]]` from OSR MSB |
| `3'b011` | Drive `uio_oe[0]` from OSR MSB; force `uio_out[0]=0` |
| `3'b100` | Drive `uio_oe[Y[2:0]]` from OSR MSB; force that `uio_out` bit to 0 |
| `3'b101` | Drive `uio_out[X[2:0]]` from OSR MSB |
| `3'b110` | Drive `uio_oe[X[2:0]]` from OSR MSB; force that `uio_out` bit to 0 |
| `3'b111` | Reserved (same as `3'b000` for decode simplicity) |

**Shift direction (locked):** each tick outputs `OSR[15]`, then `OSR <= {OSR[14:0], 1'b0}`.

For OE destinations: bit `1` → `uio_oe=1` (drive low); bit `0` → `uio_oe=0` (High-Z).

After the last bit of the `OUT`: set `OSR_EMPTY = 1`.

---

### 4.7 `PUSH` — `OPCODE = 3'b100`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|IF |CLR|     RSV       |
|[7]|[6]|     [5:0]     |
+--+--+--+--+--+--+--+--+
```

| Field | Bits | Encoding |
| --- | --- | --- |
| `IF` | `[7]` | `0` = always attempt push; `1` = push only if `ISR_FULL == 1` |
| `CLR` | `[6]` | `1` = after successful push: `ISR <= 0`, `ISR_FULL <= 0`, `ISR_COUNT <= 0` |
| `RSV` | `[5:0]` | Must be `0` |

- On success: write `ISR` into `RX_FIFO`, clear `empty`, advance write ptr.
- If `IF=1` and `ISR_FULL=0`: skip push (no ERR); still apply `DELAY` and `PC+1`.
- If FIFO full on an attempted push: set `ERR_FLAG`, do not overwrite; `PC` still advances after `DELAY`.

---

### 4.8 `PULL` — `OPCODE = 3'b101`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|BLK|     RSV           |
|[7]|     [6:0]         |
+--+--+--+--+--+--+--+--+
```

| Field | Bits | Encoding |
| --- | --- | --- |
| `BLK` | `[7]` | `1` = block until `TX_FIFO` not empty; `0` = non-blocking |
| `RSV` | `[6:0]` | Must be `0` |

- On success: `OSR <=` popped TX word; `OSR_EMPTY <= 0`.
- Non-blocking + empty: `OSR <= 0`, set `ERR_FLAG` (underflow), `OSR_EMPTY <= 1`; continue.
- Blocking + empty: stall until host pushes (or forever).

---

### 4.9 `SET` — `OPCODE = 3'b110`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|  DEST |     DATA      |
| [7:5] |     [4:0]     |
+--+--+--+--+--+--+--+--+
```

| `DEST` | Effect of `DATA[4:0]` |
| --- | --- |
| `3'b000` | `uio_out[4:0] <= DATA` (`uio_out[7:5]` unchanged); OE unchanged |
| `3'b001` | `uio_oe[4:0] <= DATA`; force `uio_out[4:0] <= 0` (safe open-drain) |
| `3'b010` | `uio_out[7:5] <= DATA[2:0]`; `DATA[4:3]` ignored |
| `3'b011` | `uio_oe[7:5] <= DATA[2:0]`; force `uio_out[7:5] <= 0` |
| `3'b100` | `X <= {11'b0, DATA}` |
| `3'b101` | `Y <= {11'b0, DATA}` |
| `3'b110` | `JMP_PIN <= DATA[3:0]`; `DATA[4]` ignored |
| `3'b111` | Single-pin poke: index=`DATA[2:0]`, value=`DATA[3]`; `uio_out[index] <= value`. `DATA[4]` must be 0 |

Then `DELAY`, then `PC <= PC + 1`.

---

### 4.10 `IRQ` — `OPCODE = 3'b111`

```
 7  6  5  4  3  2  1  0
+--+--+--+--+--+--+--+--+
|CLR|SET|  IDX  |  RSV  |
|[7]|[6]| [5:3] | [2:0] |
+--+--+--+--+--+--+--+--+
```

| Field | Bits | Encoding |
| --- | --- | --- |
| `CLR` | `[7]` | `1` = clear selected event |
| `SET` | `[6]` | `1` = set selected event |
| `IDX` | `[5:3]` | Event index |
| `RSV` | `[2:0]` | Must be `0` |

| `IDX` | Event |
| --- | --- |
| `3'b000` | Soft IRQ → raises `IRQ_OUT` sticky |
| `3'b001` | `ERR_FLAG` set/clear |
| `3'b010` | Clear RX FIFO (ptrs=0, empty=1, full=0); also `ISR_FULL=0`, `ISR_COUNT=0`. **SET ignored** |
| `3'b011` | Clear TX FIFO (ptrs=0, empty=1, full=0). **SET ignored** |
| `3'b100` | Clear `IRQ_OUT` sticky. **SET ignored** |
| `3'b101`–`3'b111` | Reserved NOP |

Priority: if both `SET` and `CLR` are 1 → **CLR wins**.  
If both 0 → NOP (timed delay only).

---

## 5. Host Programming SPI — 24-bit Control Frame

### 5.1 Physical layer

| Parameter | Value |
| --- | --- |
| Role | Slave |
| Pins | `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`, `PROG_MISO` |
| Mode | **SPI Mode 0**: `CPOL=0`, `CPHA=0` |
| Bit order | **MSB first** |
| Frame length | **24 bits** while `PROG_CS_N` is low |
| When accepted | IMEM / `CLK_DIV` / `X` / `Y` / `IMEM_PTR` writes require `CORE_RUN == 0` (else ERR). FIFO push/pop and `CTRL` / `READ_*` allowed anytime |

Timing (Mode 0):

- `PROG_CLK` idle low.
- Host changes `MOSI` on falling edge; slave samples `MOSI` on rising edge.
- Slave updates `MISO` on falling edge; host samples `MISO` on rising edge.
- First rising edge after `CS_N`↓ clocks bit 23.

### 5.2 Frame format

```
23 22 21 20 19 18 17 16 15              0
+--+--+--+--+--+--+--+--+----------------+
|   CMD    |   ADDR    |      DATA       |
|  [23:20] |  [19:16]  |     [15:0]      |
+--+--+--+--+--+--+--+--+----------------+
```

| Field | Bits | Width |
| --- | --- | ---: |
| `CMD` | `[23:20]` | 4 |
| `ADDR` | `[19:16]` | 4 |
| `DATA` | `[15:0]` | 16 |

### 5.3 Addressing 32 IMEM words with a 4-bit `ADDR`

**4-bit `ADDR` cannot uniquely address 32 words.**

**Locked solution: 5-bit auto-increment pointer `IMEM_PTR`.**

| Mechanism | Behavior |
| --- | --- |
| `CMD_SET_IMEM_PTR` | `IMEM_PTR <= DATA[4:0]` (`DATA[15:5]` ignored). `ADDR` ignored (emit `0`). |
| `CMD_WRITE_IMEM` | `IMEM[IMEM_PTR] <= DATA`; then `IMEM_PTR <= IMEM_PTR + 1` (wrap 31→0). `ADDR` ignored. |
| `CMD_READ_IMEM` | Capture `IMEM[IMEM_PTR]` into next-frame response; then `IMEM_PTR <= IMEM_PTR + 1`. `ADDR` ignored. |

`ADDR` is ignored on all IMEM commands. Host must `SET_IMEM_PTR` before a bulk load/read.

### 5.4 `CMD` opcodes

| `CMD` | Name | `CORE_RUN` | Action | Next-frame `RESP_DATA` |
| --- | --- | --- | --- | --- |
| `4'h0` | `STATUS` | any | No state change | `{8'b0, STATUS}` |
| `4'h1` | `WRITE_IMEM` | must be 0 else ERR | Write `DATA` → `IMEM[IMEM_PTR]`, inc ptr | echo `DATA` (or `{8'b0, STATUS}` on ERR) |
| `4'h2` | `READ_IMEM` | any | Read `IMEM[IMEM_PTR]`, inc ptr | IMEM word |
| `4'h3` | `SET_IMEM_PTR` | must be 0 else ERR | `IMEM_PTR <= DATA[4:0]` | `{11'b0, IMEM_PTR}` |
| `4'h4` | `WRITE_CLK_DIV` | must be 0 else ERR | `CLK_DIV <= DATA` | echo `DATA` |
| `4'h5` | `PUSH_TX` | any | Push `DATA` into TX FIFO (ERR if full) | `{8'b0, STATUS}` |
| `4'h6` | `POP_RX` | any | Pop RX FIFO (ERR if empty) | popped word (or `16'h0000` on ERR) |
| `4'h7` | `WRITE_CTRL` | any | `CTRL <= DATA[7:0]` | `{8'b0, CTRL}` |
| `4'h8` | `READ_REG` | any | `ADDR` selects register (table below) | register value |
| `4'h9` | `SOFT_RESET` | any | Soft-clear if `DATA == 16'hA5A5` (else ERR) | `{8'b0, STATUS}` |
| `4'hA` | `WRITE_X` | must be 0 else ERR | `X <= DATA` | echo `DATA` |
| `4'hB` | `WRITE_Y` | must be 0 else ERR | `Y <= DATA` | echo `DATA` |
| `4'hC`–`4'hF` | Reserved | — | Set `ERR_FLAG` | `{8'b0, STATUS}` |

#### `READ_REG` `ADDR` map (`CMD = 4'h8`)

| `ADDR` | Register | `RESP_DATA` |
| ---: | --- | --- |
| `4'h0` | `STATUS` | `{8'b0, STATUS}` |
| `4'h1` | `CTRL` | `{8'b0, CTRL}` |
| `4'h2` | `CLK_DIV` | full |
| `4'h3` | `IMEM_PTR` | `{11'b0, IMEM_PTR}` |
| `4'h4` | `PC` | `{11'b0, PC}` |
| `4'h5` | `X` | full |
| `4'h6` | `Y` | full |
| `4'h7` | `OSR` | full |
| `4'h8` | `ISR` | full |
| other | Reserved | `16'h0000` + set `ERR_FLAG` |

### 5.5 MISO return timing (locked)

MOSI and MISO shift in the **same** 24-bit frame, so the response cannot depend on the CMD just being shifted in.

**Protocol:**

1. During frame *N*, slave shifts out a **preloaded 24-bit response** prepared at end of frame *N−1* (or `0` after reset).
2. Response layout: `[23:20] RESP_CODE | [19:16] RESP_ADDR | [15:0] RESP_DATA`.
3. After `CS_N`↑ of frame *N*, slave commits command *N* and loads the response for frame *N+1*.

- Success: `RESP_CODE` = echoed `CMD`, `RESP_ADDR` = echoed `ADDR`.
- Error: `RESP_CODE = 4'hF`, `RESP_DATA` = `{8'b0, STATUS}`.

### 5.6 `STATUS` and `CTRL` bitmaps

**`STATUS[7:0]` (read-only):**

| Bit | Name | Meaning |
| ---: | --- | --- |
| 0 | `TX_EMPTY` | TX FIFO empty |
| 1 | `TX_FULL` | TX FIFO full |
| 2 | `RX_EMPTY` | RX FIFO empty |
| 3 | `RX_FULL` | RX FIFO full |
| 4 | `BUSY` | mirrors `uo_out[2]` |
| 5 | `IRQ` | mirrors `IRQ_OUT` sticky |
| 6 | `ERR` | mirrors `ERR_FLAG` sticky |
| 7 | `RUNNING` | `CORE_RUN` sampled |

**`CTRL[7:0]` (R/W, reset `0`):**

| Bit | Name | Meaning |
| ---: | --- | --- |
| 0 | `IRQ_EN` | Gate `IRQ_OUT` pad (sticky may still set internally) |
| 1 | `ERR_IRQ_EN` | Rising/sticky ERR also raises IRQ sticky |
| 2 | `FIFO_IRQ_EN` | `RX_EMPTY==0` raises IRQ sticky |
| 3 | `CLR_ERR` | Write-1-clear `ERR_FLAG` (self-clears in CTRL) |
| 4 | `CLR_IRQ` | Write-1-clear `IRQ_OUT` sticky (self-clears in CTRL) |
| 5–7 | `RSV` | Write 0; read 0 |

### 5.7 Soft reset and power-on / `rst_n`

**Hard reset (`rst_n = 0`):** all listed flops → known state (ASIC has no power-on-zero without reset).

| State | Reset value |
| --- | --- |
| `PC`, `IMEM_PTR` | `0` |
| `OSR`, `ISR`, `X`, `Y`, `CLK_DIV` | `0` |
| `CTRL` | `0` |
| FIFOs | empty (`empty=1`, `full=0`, ptrs `0`) |
| `IRQ_OUT`, `ERR_FLAG` | `0` |
| `BUSY` | `0` |
| `JMP_PIN` | `0` |
| `OSR_EMPTY` | `1` |
| `ISR_FULL`, `ISR_COUNT` | `0` |
| **IMEM contents** | **Not cleared by `rst_n`**. Undefined after cold power-up / reselection until host reloads |

**`SOFT_RESET` (`CMD=4'h9`, `DATA=16'hA5A5`):** clears `PC`, `OSR`, `ISR`, `X`, `Y`, FIFO ptrs/flags, `IRQ`/`ERR` stickies, `IMEM_PTR`, `JMP_PIN`, `OSR_EMPTY`(=1), `ISR_FULL`/`ISR_COUNT`. **Does not clear IMEM. Does not clear `CLK_DIV`.** Wrong magic → set `ERR_FLAG`, no clear.

**Deselect / power-down:** Tiny Tapeout power-gates the design; **all state including IMEM is lost**. Host must reload IMEM after reselection.

---

## 6. Verification Plan (Key Judging Criterion)

1. **Python Reference Model (`sim/golden_model.py`):** cycle-accurate ISA + SPI frame model matching this SPEC.
2. **cocotb tests:**
   - `test_prog_spi.py`: Mode 0 MSB-first 24-bit frames; IMEM fill via `SET_IMEM_PTR` + 32×`WRITE_IMEM`; one-frame readback lag.
   - `test_uart.py`: TX/RX at 115200 and 1 Mbaud via microcode.
   - `test_spi.py`: all 4 protocol SPI modes on `uio` (DUT as bit-bang engine).
   - `test_i2c.py`: Start/addr/ACK, stretch via `WAIT`, assert `uio_out` never `1` in OD mode.
   - Reset / reload after simulated power-down.
3. **Formal (SymbiYosys):** OD safety (`uio_out` never driven `1` in OD paths); FIFO no silent overwrite without `ERR`.

---

## 7. Open Questions / Assumptions

Resolved in this revision and removed from active debate: IMEM not cleared on `rst_n`; `SOFT_RESET` preserves `CLK_DIV`; `JMP_PIN` via `SET`; indexed pins via `X`/`Y`; `OSR_EMPTY` sticky; one-frame SPI lag; `ADDR` ignored on IMEM CMDs; NOP = `IRQ` with SET=CLR=0; `BUSY` high whenever `CORE_RUN`; 16-bit datapaths.

| ID | Topic | Locked choice | Note |
| --- | --- | --- | --- |
| Q1 | `ISR_COUNT` on wrap | Subtract 16 when ≥16 | Prefer simple HW; do not require exact modulo if multiple overs |
| Q2 | `IRQ_EN` vs sticky | Sticky sets even if pad gated | Pad follows `IRQ_OUT_sticky & IRQ_EN` |
| Q3 | `SET` single-pin OE | Only affects `uio_out`, not OE | Use `DEST=001/011` or `OUT` to OE for OD |
| Q4 | Concurrent SPI vs run | FIFO OK while running; IMEM write refused | Documented in §5.4 |

---

## 8. Document history

| Rev | Change |
| --- | --- |
| 0.1 | Initial architecture sketch (64/128 IMEM, 32-bit FIFOs) |
| 0.2 | Bit-level lock: 32×16 IMEM, 4×16 FIFOs, ISA maps, 24-bit SPI + `IMEM_PTR` |
| **0.3** | QoL cleanup: restore ASCII bit diagrams; lock NOP/`BUSY`/`OSR_EMPTY`/`ISR_FULL`; fix SPI response fields; drop contradictory open wording |

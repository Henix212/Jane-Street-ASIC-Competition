# SPEC.md — Reprogrammable Protocol Emulator (8x4 ASIC)

## 1. Overview

The goal is to design a deterministic hardware execution engine (inspired by RP2040 PIO blocks) capable of emulating standard serial protocols (**UART, SPI, I2C**) as well as custom protocols with single-clock-cycle precision.

The architecture relies on an **ultra-compact sequencer core** executing microcode loaded externally via a dedicated configuration SPI.

**Sizing lock (this revision):**

- Instruction memory and FIFOs are **flip-flop based only** (no IHP SRAM macros).
- Target die: Tiny Tapeout **8x4** tiles (~1.0 mm²).
- System clock target: **50 MHz** (`info.yaml` `clock_hz: 50000000`). Contest rules allow up to ~60 MHz on the demo board.
- Protocol demos are **separate programs**, each ≤ 32 instructions, reloaded over SPI. Flexibility comes from reprogramming, not from one multi-protocol image.

---

## 2. Pinout Assignment (24 Tiny Tapeout Pins)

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
| `uo_out[1]` | `IRQ_OUT` | Sticky IRQ to host (FIFO / protocol / software IRQ), gated by `CTRL.IRQ_EN` |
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

### Pin electrical mode (`PINMODE[7:0]`)

Each `uio[i]` is independently push-pull or open-drain.

| `PINMODE[i]` | Mode | Hardware rule |
| --- | --- | --- |
| `0` (reset) | Push-pull | `uio_oe[i]=1` drives `uio_out[i]` (0 or 1). `uio_oe[i]=0` = High-Z. |
| `1` | Open-drain | Hardware **forces pad `uio_out[i]=0`**. Line is driven only by `uio_oe[i]`: OE=1 pulls low; OE=0 = High-Z. External pull-up on the Pmod. |

I2C / wired-AND pins **must** set `PINMODE[i]=1`. Microcode for those pins should drive OE, not rely on `uio_out=1`. If microcode writes the `uio_out` shadow to `1` while `PINMODE[i]=1`, the pad still sees `0`.

**OE is independent of data.** After reset, `uio_oe=0`, so a later `OUT`/`SET` of `uio_out` does **not** appear on the pad until microcode sets the matching OE bit.

Pad mapping (locked):

```
uio_out_pad[i] = PINMODE[i] ? 1'b0 : uio_out_shadow[i]
uio_oe_pad[i]  = uio_oe_shadow[i]
```

---

## 3. Internal Architecture

### 3.1 Clock domains and divider

- **Single RTL clock:** every flop is clocked by Tiny Tapeout `clk` (target 50 MHz). Do **not** use `posedge PROG_CLK` as a clock.
- Asynchronous inputs, each with a **2-FF synchronizer** into `clk`:
  - `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`
  - `CORE_RUN`, `BANK_SEL[1:0]`
  - `PROTO_IN_0`, `PROTO_IN_1`
  - `uio_in[7:0]`
- SPI Mode 0 is recovered by edge-detect on the **synchronized** `PROG_CLK`.
- Host constraint: `f_PROG_CLK <= f_clk / 4` (at 50 MHz → **≤ 12.5 MHz**). Faster SPI may drop bits.
- `PROG_MISO` is registered on `clk`.
- `CLK_DIV[15:0]`: programmable integer divider.
- **Divided tick:** one instruction time unit occurs every `(CLK_DIV + 1)` system clocks.
- A protocol **bit cell is not automatically one tick**. Firmware chooses `CLK_DIV` so a tick is fine enough for the shortest interval it must time (for UART RX mid-bit sampling, tick = **half** a bit period).
- Reset value: `CLK_DIV = 16'h0000` → tick every 1 system clock.

### 3.2 Memory & FIFO Sizing (FF-only)

| Block | Depth × Width | Address / pointers | Notes |
| --- | --- | --- | --- |
| **IMEM** | **32 × 16-bit** | **5-bit** address / `PC` (`0..31`) | Writable only when `CORE_RUN == 0` |
| **TX_FIFO** | **4 × 16-bit** | 2-bit write/read ptr + `full` / `empty` | Host pushes; `PULL` consumes |
| **RX_FIFO** | **4 × 16-bit** | 2-bit write/read ptr + `full` / `empty` | `PUSH` produces; host pops |

IMEM stays **32 words** until a real demo listing exceeds that budget. Any later size change must update this SPEC before RTL.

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
| `X` | **16** | `0` | Scratch / loop counter. Decremented by `DJNZ_X`. |
| `Y` | **16** | `0` | Scratch / loop counter. Decremented by `DJNZ_Y`. |
| `CLK_DIV` | **16** | `0` | Tick divider |
| `IMEM_PTR` | **5** | `0` | Auto-inc pointer for SPI IMEM access |
| `JMP_PIN` | **4** | `0` | Pin index for `JMP PIN_HIGH` / `PIN_LOW` (same map as `WAIT.PIN_SEL`) |
| `OSR_EMPTY` | **1** | `1` | Sticky: `1` after reset or after an `OUT` finishes; cleared by successful `PULL`. Means “no fresh TX word pending”, not “OSR bits are all zero”. |
| `ISR_FULL` | **1** | `0` | Sticky: set when cumulative `IN` bits since last clear reach 16 |
| `ISR_COUNT` | **5** | `0` | Running count of `IN` bits toward `ISR_FULL` |
| `PINMODE` | **8** | `0` | Per-pin push-pull (`0`) / open-drain (`1`) |
| `uio_out` shadow | **8** | `0` | Requested push-pull data; pads force 0 on OD pins |
| `uio_oe` shadow | **8** | `0` | Per-pin output enable |
| `CTRL` | 8 | `0` | Soft enables / IRQ enables / sticky clears (see §5.6) |
| `STATUS` | 8 | see §5.6 | FIFO flags, IRQ, ERR (read-only via SPI) |

**Width change vs earlier draft:** OSR/ISR/FIFOs are **16-bit** (was 32-bit) to match the FF budget and the 16-bit SPI `DATA` field.

`SET X` / `SET Y` load a **5-bit immediate** (0..31), zero-extended. Full 16-bit preload uses `WRITE_X` / `WRITE_Y` while `CORE_RUN == 0`.

### 3.4 Execution model and instruction occupancy

1. While synchronized `CORE_RUN == 0`: sequencer halted; SPI may write IMEM / FIFOs / control regs.
2. While synchronized `CORE_RUN == 1`: each instruction at `IMEM[PC]` is fetched and executed.
3. **Occupancy (locked):**
   - `SET` / `JMP` / `IRQ` / `PUSH` / `PULL` / `NOP`: **1** action tick, then `DELAY` extra ticks.
   - `IN` / `OUT`: **COUNT** action ticks (one bit per tick), then `DELAY` extra ticks.
   - `WAIT`: stall on every `clk` until the pin matches; the match itself does not consume a divided tick; then `DELAY` ticks.
   - Blocking `PULL` stall does not count toward `DELAY`. `DELAY` starts after the FIFO pop succeeds.
4. After action + `DELAY`, `PC` advances as defined by the opcode (`PC+1` or jump target).
5. **`PC` wrap:** unsigned 5-bit; `PC + 1` after address `31` wraps to `0`. Jump targets are also 5-bit absolute addresses (`0..31`).
6. `DELAY = instr[12:8]`, range `0..31` divided ticks.

### 3.5 Host load / reload sequence (locked)

After select, cold power-up, or Tiny Tapeout reselection:

1. Drive `CORE_RUN = 0`. Pulse `rst_n` low, then high.
2. Issue one dummy 24-bit SPI frame of **all zeros** (`CMD=STATUS`). First MISO response is `0`. Do not use a dummy write command.
3. Optional: `STATUS` / `READ_REG` (remember responses lag by one frame).
4. `SET_IMEM_PTR` with `DATA[4:0] = 0`.
5. Issue **32** × `WRITE_IMEM`. Unused slots must be the NOP encoding (§4.1). IMEM is **not** cleared by `rst_n`; every slot must be rewritten.
6. `WRITE_CLK_DIV`. Optional: `WRITE_X`, `WRITE_Y`, `WRITE_PINMODE`, `WRITE_CTRL`.
7. Optional: one or more `PUSH_TX`.
8. Drive `CORE_RUN = 1`.
9. Runtime: `PUSH_TX`, `POP_RX`, `STATUS`, `READ_*`, `WRITE_CTRL` allowed. IMEM / `CLK_DIV` / `X` / `Y` / `IMEM_PTR` / `PINMODE` writes require `CORE_RUN = 0` (else `ERR_FLAG`).
10. To load a different protocol: `CORE_RUN = 0`, then repeat from step 4 (or from step 1 after reset).

Deselect / power-down loses **all** state, including IMEM. Repeat the full sequence after reselection.

Recommended halt before `SOFT_RESET`: drive `CORE_RUN = 0`, then `SOFT_RESET`. If `SOFT_RESET` is issued while `CORE_RUN` stays 1, pads go Hi-Z and execution resumes at `PC = 0` with the preserved IMEM.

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

**Software NOP (locked):** `IRQ` with `SET=0`, `CLR=0`, `IDX=0`, `RSV=0`, plus any `DELAY`. Assembler mnemonic: `NOP` / `DELAY n`. Encoding: `16'hE000` for `NOP` with `DELAY=0`. `DELAY n` is the same encoding with `DELAY=n`.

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

| `COND` | Name | Taken when | Side effect if taken |
| --- | --- | --- | --- |
| `3'b000` | `ALWAYS` | Always | none |
| `3'b001` | `X_ZERO` | `X == 0` | none (no decrement) |
| `3'b010` | `Y_ZERO` | `Y == 0` | none (no decrement) |
| `3'b011` | `DJNZ_X` | `X != 0` | `X <= X - 1` (16-bit) |
| `3'b100` | `PIN_HIGH` | Pin selected by `JMP_PIN` == 1 | none |
| `3'b101` | `PIN_LOW` | Pin selected by `JMP_PIN` == 0 | none |
| `3'b110` | `OSR_EMPTY` | `OSR_EMPTY == 1` | none |
| `3'b111` | `DJNZ_Y` | `Y != 0` | `Y <= Y - 1` (16-bit) |

`RX_FIFO` full is **not** a JMP condition. Read it from `STATUS.RX_FULL`. A `PUSH` into a full RX FIFO sets `ERR_FLAG`.

**`DJNZ` order (locked):** test `X != 0` (resp. `Y`); if true, decrement then `PC <= ADDR`; if false, `PC <= PC + 1` and **do not** decrement. No wrap below 0: the not-taken path leaves the register at 0.

**`JMP_PIN` map:** identical to `WAIT.PIN_SEL` (§4.4). Reset `JMP_PIN = 0` → `uio_in[0]`. Written by `SET DEST=JMP_PIN` (§4.9). Pin samples for `PIN_HIGH` / `PIN_LOW` use the same synchronized inputs as `WAIT`. `PIN_HIGH` / `PIN_LOW` are evaluated on the JMP action tick, from the already synchronized pin.

- Condition true: `PC <= ADDR`
- Condition false: `PC <= PC + 1` (wrap)
- `DELAY` applies after the branch decision, before the next fetch

Assembler note: a counted loop of `N` iterations with the test **at the bottom** is:

```
SET X, N-1
body:
  ...
  JMP DJNZ_X, body
```

That runs the body `N` times for `N` in 1..32 (`SET` immediate). For `N > 32`, preload `X` with `WRITE_X` while halted (`X = N-1`).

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
| `4'h0`–`4'h7` | synchronized `uio_in[0]`–`uio_in[7]` |
| `4'h8` | synchronized `ui_in[4]` (`PROTO_IN_0`) |
| `4'h9` | synchronized `ui_in[5]` (`PROTO_IN_1`) |
| `4'hA`–`4'hF` | Reserved → read as `0` |

Behavior:

1. Stall while the sampled pin ≠ `POL`. Sample **every `clk`** on the synchronized input.
2. When the pin matches `POL`, apply `DELAY` on **divided ticks**.
3. Then `PC <= PC + 1`.

No glitch filter beyond the 2-FF input synchronizer. Board-level noise belongs on the Pmod / firmware.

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
| `COUNT` | `[4:0]` | Bits to shift in. **`0` means 16**. **`17..31` saturate to 16**. |

| `SRC` | Meaning |
| --- | --- |
| `3'b000` | synchronized `uio_in[0]` |
| `3'b001` | synchronized `uio_in[1]` |
| `3'b010` | synchronized `uio_in[Y[2:0]]` |
| `3'b011` | synchronized `PROTO_IN_0` (`ui_in[4]`) |
| `3'b100` | synchronized `PROTO_IN_1` (`ui_in[5]`) |
| `3'b101` | synchronized `uio_in[X[2:0]]` |
| `3'b110` | Reserved → sample `0` |
| `3'b111` | Reserved → sample `0` |

**Shift direction (locked):** MSB-first into `ISR`: each bit does `ISR <= {ISR[14:0], sample}`.

On each of the `COUNT` action ticks: sample the source, then shift into `ISR`. Then apply `DELAY`.

**`ISR_FULL`:** each `IN` adds the effective `COUNT` (1..16) to `ISR_COUNT`. When `ISR_COUNT >= 16`, set `ISR_FULL` and `ISR_COUNT <= ISR_COUNT - 16`. If the add would exceed 31, clamp `ISR_COUNT` to 16 and set `ISR_FULL`. Cleared by successful `PUSH` with `CLR`, `IRQ` clear-RX, or hard/soft reset.

Bit loops of 1..16 bits **at one tick per bit** use `COUNT`. If a tick is shorter than a bit cell, use `IN COUNT=1` plus `DELAY` / `DJNZ`.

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
| `COUNT` | `[4:0]` | Bits to shift out. **`0` means 16**. **`17..31` saturate to 16**. |

| `DST` | Meaning |
| --- | --- |
| `3'b000` | Drive `uio_out` shadow bit 0 from OSR MSB; OE unchanged |
| `3'b001` | Drive `uio_out` shadow bit 1 from OSR MSB; OE unchanged |
| `3'b010` | Drive `uio_out` shadow bit `Y[2:0]` from OSR MSB |
| `3'b011` | Drive `uio_oe` shadow bit 0 from OSR MSB; force that `uio_out` shadow bit to 0 |
| `3'b100` | Drive `uio_oe` shadow bit `Y[2:0]` from OSR MSB; force that `uio_out` shadow bit to 0 |
| `3'b101` | Drive `uio_out` shadow bit `X[2:0]` from OSR MSB |
| `3'b110` | Drive `uio_oe` shadow bit `X[2:0]` from OSR MSB; force that `uio_out` shadow bit to 0 |
| `3'b111` | Reserved (same as `3'b000` for decode simplicity) |

**Shift direction (locked):** each action tick outputs `OSR[15]`, then `OSR <= {OSR[14:0], 1'b0}`.

For OE destinations: bit `1` → `uio_oe=1`; bit `0` → `uio_oe=0` (High-Z).

If the destination pin has `PINMODE=1`, the pad `uio_out` bit is forced `0`. Open-drain programs should use OE destinations.

`OUT` to a data destination does **not** set OE. Firmware must enable the pad first.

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
- Blocking + empty: stall until host pushes (or forever). `DELAY` starts only after the pop.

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
| `3'b000` | `uio_out` shadow `[4:0] <= DATA` (`[7:5]` unchanged); OE unchanged. OD pins still force pad data 0. |
| `3'b001` | `uio_oe` shadow `[4:0] <= DATA`; force `uio_out` shadow `[4:0] <= 0` |
| `3'b010` | `uio_out` shadow `[7:5] <= DATA[2:0]`; `DATA[4:3]` ignored. OD pins still force pad data 0. |
| `3'b011` | `uio_oe` shadow `[7:5] <= DATA[2:0]`; force `uio_out` shadow `[7:5] <= 0` |
| `3'b100` | `X <= {11'b0, DATA}` |
| `3'b101` | `Y <= {11'b0, DATA}` |
| `3'b110` | `JMP_PIN <= DATA[3:0]`; `DATA[4]` ignored |
| `3'b111` | Single-pin poke: index=`DATA[2:0]`, value=`DATA[3]`; `uio_out` shadow `[index] <= value`. `DATA[4]` must be 0. If `PINMODE[index]=1`, pad data stays 0. OE unchanged. |

Then `DELAY`, then `PC <= PC + 1`.

I2C programs should set OE with `DEST=001/011` or `OUT` to OE, and set `PINMODE` bits over SPI before `CORE_RUN=1`.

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
| `3'b000` | Soft IRQ → raises IRQ sticky |
| `3'b001` | `ERR_FLAG` set/clear |
| `3'b010` | Clear RX FIFO (ptrs=0, empty=1, full=0); also `ISR_FULL=0`, `ISR_COUNT=0`. **SET ignored** |
| `3'b011` | Clear TX FIFO (ptrs=0, empty=1, full=0). **SET ignored** |
| `3'b100` | Clear IRQ sticky. **SET ignored** |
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
| RTL clock | `clk` only; SPI pins synchronized with 2 FF |
| Mode | **SPI Mode 0**: `CPOL=0`, `CPHA=0` (host view) |
| Bit order | **MSB first** |
| Frame length | **24 bits** while `PROG_CS_N` is low |
| Max `PROG_CLK` | `f_clk / 4` |
| When accepted | IMEM / `CLK_DIV` / `X` / `Y` / `IMEM_PTR` / `PINMODE` writes require synchronized `CORE_RUN == 0` (else ERR). FIFO push/pop and `CTRL` / `READ_*` allowed anytime |

Timing (Mode 0, host view):

- `PROG_CLK` idle low.
- Host changes `MOSI` on falling edge; slave samples `MOSI` on rising edge.
- Slave updates `MISO` on falling edge; host samples `MISO` on rising edge.
- First rising edge after `CS_N`↓ clocks bit 23.

RTL implements that host timing by oversampling the synchronized SPI pins on `clk`.

If `CS_N` rises before 24 bits, the partial frame is discarded and no command is committed.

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
| `4'hC` | `WRITE_PINMODE` | must be 0 else ERR | `PINMODE <= DATA[7:0]` | `{8'b0, PINMODE}` |
| `4'hD`–`4'hF` | Reserved | — | Set `ERR_FLAG` | `{8'b0, STATUS}` |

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
| `4'h9` | `PINMODE` | `{8'b0, PINMODE}` |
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
| 5 | `IRQ` | mirrors internal IRQ sticky (before `IRQ_EN` pad gate) |
| 6 | `ERR` | mirrors `ERR_FLAG` sticky |
| 7 | `RUNNING` | synchronized `CORE_RUN` |

**`CTRL[7:0]` (R/W, reset `0`):**

| Bit | Name | Meaning |
| ---: | --- | --- |
| 0 | `IRQ_EN` | Gate `IRQ_OUT` pad (sticky may still set internally) |
| 1 | `ERR_IRQ_EN` | Sticky ERR also raises IRQ sticky |
| 2 | `FIFO_IRQ_EN` | `RX_EMPTY==0` raises IRQ sticky |
| 3 | `CLR_ERR` | Write-1-clear `ERR_FLAG` (self-clears in CTRL) |
| 4 | `CLR_IRQ` | Write-1-clear IRQ sticky (self-clears in CTRL) |
| 5–7 | `RSV` | Write 0; read 0 |

`IRQ_OUT` pad = IRQ sticky AND `CTRL.IRQ_EN`.

### 5.7 Soft reset and power-on / `rst_n`

**Hard reset (`rst_n = 0`):** all listed flops → known state (ASIC has no power-on-zero without reset).

| State | Reset value |
| --- | --- |
| `PC`, `IMEM_PTR` | `0` |
| `OSR`, `ISR`, `X`, `Y`, `CLK_DIV` | `0` |
| `CTRL` | `0` |
| FIFOs | empty (`empty=1`, `full=0`, ptrs `0`) |
| IRQ sticky, `ERR_FLAG` | `0` |
| `BUSY` | `0` |
| `JMP_PIN` | `0` |
| `OSR_EMPTY` | `1` |
| `ISR_FULL`, `ISR_COUNT` | `0` |
| `PINMODE` | `8'h00` (all push-pull) |
| `uio_oe` shadow / pad | `8'h00` (all High-Z / input) |
| `uio_out` shadow / pad | `8'h00` |
| Input synchronizers | `0` until pins propagate |
| SPI shifter | idle, MISO response `0` |
| **IMEM contents** | **Not cleared by `rst_n`**. Undefined after cold power-up / reselection until host reloads all 32 words |

**`SOFT_RESET` (`CMD=4'h9`, `DATA=16'hA5A5`):** clears `PC`, `OSR`, `ISR`, `X`, `Y`, FIFO ptrs/flags, IRQ/`ERR` stickies, `IMEM_PTR`, `JMP_PIN`, `OSR_EMPTY`(=1), `ISR_FULL`/`ISR_COUNT`, `PINMODE`, `uio_oe`, `uio_out` shadow. **Does not clear IMEM. Does not clear `CLK_DIV`.** Wrong magic → set `ERR_FLAG`, no clear.

**Deselect / power-down:** Tiny Tapeout power-gates the design; **all state including IMEM is lost**. Host must reload IMEM after reselection (§3.5).

---

## 6. Example programs (each ≤ 32 instructions)

These are **separate** IMEM images. Switching protocol means halt + reload (§3.5). Instruction counts are budgets; the assembler listings live with the toolchain.

Timing reminder: one `IN`/`OUT` bit takes **one tick**. If RX must sample mid-bit, set `CLK_DIV` so one tick = half a bit period, then use `IN COUNT=1` plus `DELAY`, not `IN COUNT=8`.

### 6.1 `uart_8n1` — TX+RX, 8 data bits, no parity

Host: `PINMODE=8'h00`, `CLK_DIV` set so one tick = half bit period, enable TX OE after run, idle TX high.

Budget sketch (≤ 32):

- TX: `PULL` block → start bit → 8× (`OUT 1` + `DELAY` to fill the bit cell) **or** `OUT 8` if tick = 1 bit and RX is a separate reload
- Prefer one combined image: tick = half bit; TX uses `OUT 1` + delay; RX uses `WAIT` start → delay to mid-start/mid-bit → 8× `IN 1` with delay → `PUSH` → stop check
- Fits with a `DJNZ` bit loop rather than unrolling 8 copies

A TX-only or RX-only reload may set tick = 1 bit time and use `OUT 8` / `IN 8`.

### 6.2 `spi_master_mode0` — CPOL=0, CPHA=0, 8-bit frames

Host: `PINMODE=8'h00`. Pins: MOSI, MISO/`PROTO_IN`, SCLK, CS_N. Enable OE on outputs.

Budget sketch (≤ 32):

- Idle CS released/high, SCLK low
- `PULL` block → assert CS → bit loop (`OUT 1` MOSI, `SET` SCLK, `IN 1` MISO, `SET` SCLK) with `DJNZ`
- Deassert CS → `PUSH` → jump

Mode 1/2/3 are other reloads, not hardcoded FSMs. If tick = half SCLK period, `DELAY` places the sample edge.

### 6.3 `i2c_master_od` — START, 7-bit addr, ACK, clock stretch

Host: `PINMODE` bits for SDA and SCL = `1`. Microcode drives **OE only**.

Budget sketch (≤ 32):

- Idle: SDA/SCL released (OE=0)
- START: SDA OE=1, then SCL OE=1
- Bit loop: `OUT` 1 OE bit, SCL edges with `SET`/`OUT` OE, `WAIT` SCL high for stretch
- ACK sample, NACK → `IRQ ERR`
- STOP / repeated START, `PUSH` read data if needed

If a real listing exceeds 32 words, raise IMEM size in this SPEC **before** RTL. Do not silently add SRAM.

---

## 7. Verification Plan (Key Judging Criterion)

1. **Python Reference Model (`sim/golden_model.py`):** cycle-accurate ISA + SPI frame model matching this SPEC, including occupancy, `DJNZ`, `WAIT` on `clk`, `PINMODE` pad clamp, OE vs data, and one-frame MISO lag.
2. **cocotb tests:**
   - `test_prog_spi.py`: Mode 0 MSB-first 24-bit frames; load sequence §3.5; dummy zero frame; IMEM fill via `SET_IMEM_PTR` + 32×`WRITE_IMEM`; one-frame readback lag; `PROG_CLK` slower than `clk/4`.
   - `test_uart.py`: TX/RX at 115200 and 1 Mbaud via `uart_8n1` microcode.
   - `test_spi.py`: all 4 protocol SPI modes on `uio` as **reloaded** microcode, not hardcoded FSMs.
   - `test_i2c.py`: Start/addr/ACK, stretch via `WAIT`, `PINMODE` OD, assert pad `uio_out` never `1` on OD pins.
   - Reset / `SOFT_RESET` pad Hi-Z / reload after simulated power-down.
3. **Formal (SymbiYosys):** OD safety (`PINMODE[i]=1` ⇒ pad `uio_out[i]=0`); FIFO no silent overwrite without `ERR`.

---

## 8. Open Questions / Assumptions

Resolved and locked: IMEM not cleared on `rst_n`; `SOFT_RESET` preserves `CLK_DIV` but clears pads/`PINMODE`; `JMP_PIN` via `SET`; indexed pins via `X`/`Y`; `OSR_EMPTY` sticky; one-frame SPI lag; `ADDR` ignored on IMEM CMDs; NOP = `IRQ` with SET=CLR=0; `BUSY` high whenever `CORE_RUN`; 16-bit datapaths; `DJNZ_X`/`DJNZ_Y`; `WAIT` on `clk`; `PINMODE`; SPI oversampled on `clk`; load sequence §3.5; 32-word IMEM until a demo overflows; FF-only storage; instruction occupancy; input 2-FF sync; `COUNT` saturate; OE independent of data.

| ID | Topic | Locked choice | Note |
| --- | --- | --- | --- |
| Q1 | `ISR_COUNT` on wrap | Subtract 16 when ≥16 | Prefer simple HW; clamp if add would exceed 31 |
| Q2 | `IRQ_EN` vs sticky | Sticky sets even if pad gated | Pad follows `IRQ_sticky & IRQ_EN` |
| Q3 | `SET` single-pin OE | Only affects `uio_out` shadow, not OE | Use `DEST=001/011` or `OUT` to OE for OD |
| Q4 | Concurrent SPI vs run | FIFO OK while running; IMEM/`PINMODE` write refused | Documented in §5.4 |
| Q5 | IMEM size | Stay at 32 until a §6 listing exceeds 32 | Then revise SPEC before RTL |
| Q6 | UART combined TX+RX | tick = half bit; bit loops with `DJNZ` | TX-only/RX-only may use tick = 1 bit and `COUNT=8` |

---

## 9. Document history

| Rev | Change |
| --- | --- |
| 0.1 | Initial architecture sketch (64/128 IMEM, 32-bit FIFOs) |
| 0.2 | Bit-level lock: 32×16 IMEM, 4×16 FIFOs, ISA maps, 24-bit SPI + `IMEM_PTR` |
| 0.3 | QoL cleanup: restore ASCII bit diagrams; lock NOP/`BUSY`/`OSR_EMPTY`/`ISR_FULL`; fix SPI response fields; drop contradictory open wording |
| 0.4 | Freeze remaining RTL holes: `DJNZ`, `WAIT` on `clk`, `PINMODE`, pin reset, SPI CDC, load sequence, ≤32-word demo programs |
| **0.5** | Restore Markdown; lock occupancy, half-bit UART ticks, input sync, OE vs data, `COUNT` saturate, dummy SPI frame, short-CS abort |

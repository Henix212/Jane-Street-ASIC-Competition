# SPEC.md — Reprogrammable Protocol Emulator (8x4 ASIC)

## 1. Overview
The goal is to design a deterministic hardware execution engine (inspired by RP2040 PIO blocks) capable of emulating standard serial protocols (**UART, SPI, I2C**) as well as custom protocols with single-clock-cycle precision.

The architecture relies on an **ultra-compact sequencer core** executing microcode loaded externally via a dedicated configuration interface.

---

## 2. Pinout Assignment (24 Tiny Tapeout Pins)

### Dedicated Inputs (`ui_in[7:0]`) — Control & Programming Interface
- `ui_in[0]`: `PROG_CLK` (Slave SPI clock to load program memory and TX data)
- `ui_in[1]`: `PROG_MOSI` (Incoming data for instruction memory / TX FIFO)
- `ui_in[2]`: `PROG_CS_N` (Active-low Chip Select for the programming interface)
- `ui_in[3]`: `CORE_RUN` (`1` = run sequencer, `0` = halt / programming mode)
- `ui_in[4]`: `PROTO_IN_0` (Dedicated protocol input, e.g., UART RX or fast MISO)
- `ui_in[5]`: `PROTO_IN_1` (Additional dedicated protocol input)
- `ui_in[7:6]`: Reserved (bank select / debug mode)

### Dedicated Outputs (`uo_out[7:0]`) — Status & Fast Outputs
- `uo_out[0]`: `PROG_MISO` (Readback of received data from RX FIFO / status registers)
- `uo_out[1]`: `IRQ_OUT` (Interrupt to host controller: FIFO empty/full or protocol event)
- `uo_out[2]`: `BUSY` (Indicates the sequencer core is actively running)
- `uo_out[3]`: `ERR_FLAG` (Protocol error flag: I2C NACK, UART framing error, FIFO overflow)
- `uo_out[7:4]`: `DEBUG_STATE[3:0]` (Program Counter PC lower bits or internal FSM state for logic analyzer)

### Bidirectional Pins (`uio[7:0]`) — Protocol Bus
- `uio[0]`: **CH0** (UART TX / SPI MOSI / I2C SDA)
- `uio[1]`: **CH1** (UART RX / SPI MISO / I2C SCL)
- `uio[2]`: **CH2** (SPI SCLK)
- `uio[3]`: **CH3** (SPI CS_N)
- `uio[7:4]`: **CH4..CH7** (4 programmable auxiliary channels or 2nd independent bus)

---

## 3. Internal Architecture

### 3.1 Clock and Fractional Divider
- System clock (`clk`): target **50 MHz** (20 ns period).
- Programmable **16-bit clock divider** (`CLK_DIV`) to accurately generate standard baud rates (9600 baud UART up to 10+ MHz SPI).

### 3.2 Instruction Memory (IMEM)
- **Size:** 64 or 128 instructions of **16 bits** each (implemented via registers or SRAM depending on floorplan budget).
- Writable only when `CORE_RUN == 0`.

### 3.3 Sequencer Registers
- `PC` (Program Counter): 7 bits.
- `OSR` (Output Shift Register): 32-bit shift register for serialization (TX).
- `ISR` (Input Shift Register): 32-bit shift register for deserialization (RX).
- `X`, `Y`: Two 16-bit scratchpad registers (bit counters or delay loops).
- `TX_FIFO` / `RX_FIFO`: 4-word deep, 32-bit wide FIFOs.

---

## 4. Instruction Set Architecture (ISA — 16-bit)

Each instruction is 16 bits wide: `[15:13] OPCODE` | `[12:8] DELAY (0..31 cycles)` | `[7:0] OPERANDS`.
The `DELAY` field stalls execution for up to 31 divided clock cycles after executing the instruction without requiring extra `NOP` instructions (guaranteeing strict cycle-accurate timing).

1. **`JMP` (000)**: Conditional jump (`ALWAYS`, `X_ZERO`, `Y_ZERO`, `PIN_HIGH`, `PIN_LOW`, `OSR_EMPTY`).
2. **`WAIT` (001)**: Stalls the core until a target pin (`uio[0..7]` or `ui_in[4..5]`) reaches `0` or `1` (essential for I2C clock stretching and UART start-bit detection).
3. **`IN` (010)**: Samples `N` bits from a source pin and shifts them into `ISR`.
4. **`OUT` (011)**: Shifts `N` bits out of `OSR` and drives target pins (`uio_out` or `uio_oe` for open-drain).
5. **`PUSH` (100)**: Pushes `ISR` contents into `RX_FIFO`.
6. **`PULL` (101)**: Loads `OSR` from `TX_FIFO` (blocking or non-blocking).
7. **`SET` (110)**: Immediately drives pin state or direction (`OE`) on a pin group, or loads an immediate value into `X`/`Y`.
8. **`IRQ` (111)**: Sets or clears a hardware interrupt flag.

---

## 5. Verification Plan (Key Judging Criterion)
1. **Python Reference Model (`sim/golden_model.py`):** Cycle-accurate simulator of the ISA.
2. **cocotb Unit Tests:**
   - `test_uart.py`: TX and RX at 115200 baud and 1 Mbaud, stop-bit verification, and framing error detection.
   - `test_spi.py`: Validation of all 4 modes (CPOL=0/1, CPHA=0/1) in loopback.
   - `test_i2c.py`: Full transaction with Start, 7-bit address, ACK/NACK, strict assertion that `uio_out` is never driven high (`1'b1`) in open-drain mode, and slave clock-stretching tests.
3. **Formal Verification (SymbiYosys):** Mathematical proof that `uio_oe` and `uio_out` never create a bus contention/short-circuit in I2C mode and that FIFOs never silently overflow.

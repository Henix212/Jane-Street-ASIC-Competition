# SPEC.md — LUMEN-4 Cycle-Exact Protocol Instrument (8x4 ASIC)

Implementation source of truth for `tt_um_Henix212_lumen`. Contest constraints live in [`RULES.md`](RULES.md). Explanatory documents live under [`docs/`](docs/).

**Revision 1.0.** This revision replaces the 32×16 flip-flop sequencer of rev 0.6. IHP SRAM is enabled. The ISA is 32-bit. Four engines share a pin fabric. Protocol programs remain microcode. Line physics (CRC, stuffing, NRZI, Manchester, DPLL) is ISA-addressable datapath, not a protocol FSM.

## Contents

1. [Overview and ceiling](#1-overview-and-ceiling)
2. [Contest constraints that do not move](#2-contest-constraints-that-do-not-move)
3. [Differentiating features](#3-differentiating-features)
4. [Physical floorplan and SRAM](#4-physical-floorplan-and-sram)
5. [Pinout, MODE, and pad electrical rules](#5-pinout-mode-and-pad-electrical-rules)
6. [Clock, CDC, NCO, and pads](#6-clock-cdc-nco-and-pads)
7. [System architecture](#7-system-architecture)
8. [Engine microarchitecture](#8-engine-microarchitecture)
9. [LINE datapath](#9-line-datapath)
10. [TRACE, SNIFF, MITM, LOOP](#10-trace-sniff-mitm-loop)
11. [Instruction set architecture](#11-instruction-set-architecture-isa--32-bit)
12. [Host SPI](#12-host-spi)
13. [Reset, BIST, deselect](#13-reset-bist-deselect)
14. [Program catalogue](#14-program-catalogue)
15. [Pmod and external parts](#15-pmod-and-external-parts)
16. [Toolchain and timing contracts](#16-toolchain-and-timing-contracts)
17. [Host experience](#17-host-experience)
18. [Verification](#18-verification)
19. [Sign-off, electrical safety, refusals](#19-sign-off-electrical-safety-refusals)
20. [Document history](#20-document-history)

---

## 1. Overview and ceiling

LUMEN-4 is a cycle-exact bus instrument. A host loads 32-bit microcode over a dedicated SPI. Four identical engines then read pins, drive pins, recover clocks, encode lines, check CRCs, capture transitions, and optionally splice two buses. UART, SPI, I2C, USB LS, 10 Mbit Ethernet MAC, CAN, JTAG/SWD, PS/2, and protocols invented after tape-out are programs. They are not hardcoded FSMs.

Jane Street’s stated use is hardware debug and reverse engineering. An emulator that only replays UART, SPI, and I2C leaves half of that problem unsolved. Silicon that measures an unknown line, proposes a protocol, emulates it, then breaks it at a chosen cycle is the unused angle.

```
                    host SPI (ui_in[2:0])
                           |
                           v
                    2-FF + SPI slave ---- burst IMEM / regs / FIFOs / TRACE
                           |
     +---------------------+----------------------------------+
     |                     |                                  |
     v                     v                                  v
 IMEM 4x 256x32      ENGINE 0..3                         TRACE + SNIFF
 private 1P SRAM     NCO + LINE + FIFOs                  1024x16 SRAM
     |                     |                                  |
     |                     v                                  |
     |              PIN FABRIC (PINMAP, OD, contention) <-----+
     |                     |
     +---------------------+---- uio[7:0] / PROTO_IN[3:0]
```

Flexibility remains the contest criterion. Changing protocol means halt one engine or all engines, load a bank, run. Accelerators do not implement USB or Ethernet. They implement the physics those protocols share. A protocol the jury invents after fabrication ignores the accelerators or reuses them.

### 1.1 What this revision changes

| Rev 0.6 | LUMEN-4 rev 1.0 |
| --- | --- |
| 1 sequencer, IMEM 32×16 FF | 4 engines, IMEM 4×256×32 SRAM |
| TX/RX FIFO 4×16 FF | Per-engine TX/RX 16×32 in SRAM, plus splice FIFOs |
| Halt, 32 `WRITE_IMEM` frames | Burst load, banks A/B, atomic swap |
| Separate UART / SPI / I2C images | Concurrent controller and target roles |
| No capture | On-die TRACE with cycle timestamps |
| No datapath accelerators | Programmable CRC, NRZI, stuffing, Manchester, DPLL |
| USB / Ethernet / CAN absent | USB LS host and device, RMII 10 Mbit MAC, CAN, JTAG/SWD, PS/2 |
| Golden model + cocotb | Constrained-random, multi-engine formal, GL, timing contracts |
| `BANK_SEL` consumed unused | `PROTO_IN_2`, `PROTO_IN_3` |
| `DEBUG_STATE = PC[3:0]` only | Muxed PC, TRACE nibble, DPLL phase |
| Clock target 50 MHz | Clock target 60 MHz |
| Top `tt_um_Henix212_proto_emu` (retired) | Top `tt_um_Henix212_lumen` |

Revision 0.6 encodings, 24-bit SPI frames, 5-bit PC, and FF-only storage are retired. RTL, `info.yaml`, assembler, and tests follow this document before any further ISA or SRAM change.

### 1.2 Write-up sentence

LUMEN-4 does not put protocols in silicon. It puts in silicon what protocols have in common — time, edges, stuffing, CRC, contention, capture — and leaves the rest to the program. The chip can be taught a protocol it has never seen. It can also measure a protocol nobody taught it.

---

## 2. Contest constraints that do not move

These remain locked by [`RULES.md`](RULES.md):

- Process: IHP 130 nm CMOS5L, Tiny Tapeout IHP Verilog template, **main** branch.
- Area: `info.yaml` tiles `"8x4"`.
- Pins: 8 in, 8 out, 8 bidir, plus `clk` and `rst_n`. No analog pads.
- One RTL clock: Tiny Tapeout `clk`. No `posedge PROG_CLK`.
- All sequential state recovers through active-low `rst_n`. Flops have no power-on-zero.
- Deselect (`ena=0`) powers the design down and loses all state, including SRAM. The host reloads after reselection.
- Internal analog or mixed-signal is allowed only if precheck passes. LUMEN-4 uses digital NCO and DPLL. It does not instantiate a PLL.
- Submission: public repo, RTL, tests, passing GDS and precheck, architecture and ISA docs, toolchain and example programs, verification write-up. Gate-level simulation is strongly recommended.
- IHP SRAM macros are allowed, including more than one, if the design fits and passes precheck.

SRAM is now required. A 1024×32 instruction memory in flip-flops is 32768 storage flops and does not fit the 8x4 budget. The rev 0.6 FF-only lock is withdrawn by this revision.

---

## 3. Differentiating features

### 3.1 F1 — Line-physics datapath, not protocol silicon

Each engine owns a LINE block configured by microcode and by host registers. No USB FSM, Ethernet FSM, or CAN FSM exists in RTL.

**CRC / LFSR.** Width 5..32. Polynomial, seed, input reflection, output reflection, and final XOR are programmable. `CRC STEP` consumes 1..32 bits from `OSR` and updates the remainder. USB CRC5 and CRC16, CAN CRC-15, Ethernet CRC-32, and a custom polynomial use the same unit.

**Line coder.** Modes: NRZ, NRZI, Manchester, differential Manchester, PWM. `LINE OUT` emits `COUNT` encoded symbols. The pad sees the waveform, not the logical bit.

**Bit stuff.** Programmable run threshold (USB = 6, CAN = 5). After N identical bits the transmitter inserts the inverse bit. The receiver destuffs and raises `STUFF_ERR` if the rule breaks.

**Digital DPLL.** Oversamples two pins (USB D+/D−, or a Manchester pair). Outputs: `BIT_STROBE`, `SE0`, K/J, phase error. `WAIT BIT_STROBE` slaves the engine to the recovered clock, not to the local NCO.

**Why this wins.** The contest FAQ states that for USB and Ethernet, the more line coding, CRC, and clock recovery the chip performs itself, the better. Doing that without wiring USB or Ethernet preserves flexibility. A PIO clone that bit-bangs USB LS at 1.5 Mbit/s fights pad jitter (~10 ns estimate) and board-clock tolerance. The DPLL makes bit-bang closed-loop.

**Immediate demo.** Attach a USB LS device. The chip enumerates, or is enumerated. The UI shows DPLL phase, stuffing events, CRC pass/fail. Load a nonsense CRC polynomial: the same unit still runs. That is the proof it is not a USB block.

### 3.2 F2 — On-die logic analyser and timing contract

TRACE is independent of the engines.

- Free-running 32-bit cycle counter. Cleared only by `rst_n` or `TRACE_ARM`.
- Every transition of `uio_in[7:0]`, `PROTO_IN[3:0]`, plus OE/contention mask bits, writes `{t[23:0], pins[15:0]}` into SRAM 1024×16, or a run-length compressed stream of up to 2048 logical events.
- Triggers: edge, pattern, `PC==`, stuffing error, CRC error, engine IRQ, WAIT timeout.
- RLE mode: if no watched pin moves, only the time delta is stored. USB idle and UART 115200 keep a whole frame.
- Dump: SPI burst, or nibble stream on `DEBUG[3:0]` at one word every N clocks.

The assembler emits more than hex. Each program ships a timing contract:

- WCET of every basic block in `clk` cycles
- baud error versus the fractional NCO
- pins touched, mandatory open-drain, initial OE
- worst-case WAIT stall

**Why this wins.** Verification is a heavy criterion. An analyser in the die makes timing observable on silicon, not only in simulation. The contract turns “it looks like it works” into “the UART bit is 8.680 µs ± 1 clk”.

**Immediate demo.** UART 1 Mbaud in TX→RX loopback. The UI overlays the TRACE waveform and the decode. A histogram of bit widths appears. The maximum deviation is shown in nanoseconds.

### 3.3 F3 — Protocol inference (SNIFF)

In `MODE=SNIFF` every `uio` is forced High-Z. TRACE captures. A light on-chip classifier plus the host:

- Pulse-width histogram per pin: 16 bins, min, max, median.
- Cross-correlation `pin_i × pin_j`: clock-versus-data (SPI, I2C, JTAG) versus asynchronous (UART).
- Detect idle, start bit, open-drain ACK, USB SE0, CAN SOF.
- Rate estimate: `baud ≈ f_clk / median_width`.
- Result: `{class, pins, baud, polarity, open-drain?}` plus a score.

The host proposes a mapping. One action loads the emulator program and the decoder. If the score is low, the chip stays in sniffer mode and reports a useful unknown, for example `unknown serial, 1.02 µs unit, 2-wire OD`.

**Why this wins.** Almost every entry will demonstrate known protocols. Almost none will demonstrate that the chip helps discover a protocol. That is Jane Street’s actual job. The classifier proposes. The program speaks. The chip stays reprogrammable.

**Immediate demo.** Unknown UART device, undocumented baud. In under one second: `UART 8N1, 38400, TX=uio[2], RX=uio[5]`. Reload, echo.

### 3.4 F4 — Cycle-exact MITM and programmable fault injection

`MODE=MITM`: `uio[3:0]` is side A, `uio[7:4]` is side B. Two engines are coupled.

- Engine 0 reads A and pushes an inter-engine FIFO.
- Engine 1 retransmits toward B, optionally after a mutation program.
- `FAULT {op, bit_index, delay_cycles}`: flip, drop, stretch, force SE0, NACK, CRC XOR, I2C clock stretch, SPI CS glitch.
- Splice delay is bounded and measured by TRACE (A→B latency in cycles).
- Open-drain clamp remains. I2C MITM never drives a pad to 1.

**Why this wins.** An emulator talks to a device. An instrument sits between two devices. Faults are microcode. A new glitch type does not require RTL.

**Immediate demo.** I2C EEPROM between a real host and LUMEN. Nominal transaction: identical dumps on both sides. `FAULT FLIP bit=3` on one byte: NACK or corrupt read, TRACE highlights the faulty bit. SPI: one-cycle CS glitch in the middle of a byte.

### 3.5 F5 — Four engines, pin coupling, simultaneous roles

Four identical engines, each with:

- IMEM window 256×32, bank A or bank B
- 32-bit fractional NCO
- 32-bit `X`/`Y`, 32-bit `OSR`/`ISR`, 4-deep call stack
- 5-bit side-set: up to 5 pins updated in the same cycle as `IN`/`OUT`/`JMP`
- autopush / autopull, threshold 1..32
- 8 inter-engine IRQ flags
- `WAIT` on pin, flag, `BIT_STROBE`, or timeout

Pin arbitration: `PINMAP[engine][pin] = {OWNER, OD, OE_RESET}`. A drive conflict raises `ERR_CONTENTION`, cuts both offending OE bits on the next cycle, and leaves the pads High-Z. Fail-closed.

Coupling: one pin may be a clock observed by several engines. SPI example: engine 0 generates SCLK, engine 1 samples MISO on SCLK edges through `WAIT`, with no second clock generator.

**Why this wins.** The FAQ states that concurrent protocols and both controller and target roles are a plus. Four engines keep UART console, I2C target, SPI flash read, and JTAG TAP on independent timings. A single 50 MHz core does not hold four independent timings cleanly.

**Immediate demo.** One bitstream: UART 115200 terminal on `uio[1:0]`, I2C EEPROM 400 kHz on `uio[3:2]`, SPI mode 3 on `uio[7:4]`. Three live decoders. Reload one engine without stopping the others.

---

## 4. Physical floorplan and SRAM

4-tile height is approximately 620 µm of core. On CMOS5L, SRAM macros are placed upright only. A 90° rotation is not used.

### 4.1 Primary placement (locked)

| Macro | Role | Outline (µm) | Why |
| --- | --- | --- | --- |
| 4 × `RM_IHPSG13_1P_256x32_c2_bm_bist` | Private IMEM per engine, 256×32 | 416.64 × 118.78 each | One fetch per engine per cycle. Zero fetch contention. USB timing simpler. |
| `RM_IHPSG13_1P_1024x16_c2_bm_bist` | TRACE | 236.80 × 336.46 | Capture |
| `RM_IHPSG13_1P_512x32_c2_bm_bist` | FIFOs, splice, SNIFF histograms, scratch | 416.64 × 191.34 | Data plane |

Six macros are allowed. Precheck and PDN decide whether all six survive. SRAM outline area is approximately 0.27 mm². Remaining logic is compatible with the ~1K cells/tile estimate once IMEM is no longer flip-flops.

Floorplan intent: IMEM macros occupy the lower rows in a 2×2 group (height 2 × 118.78 µm). TRACE (336 µm tall) and DATA sit beside or above, upright, with `ExtendPowerStripes` and a PDN that actually powers every macro. Magic DRC markers inside macros are non-fatal. KLayout DRC and LVS are the sign-off checks.

### 4.2 Documented fallback if six macros break PDN or precheck

| Macro | Role |
| --- | --- |
| `RM_IHPSG13_2P_1024x32` | Shared IMEM 1024×32. Port A: engine fetch. Port B: host write of the inactive bank. Outline 685.49 × 385.37 µm. |
| `RM_IHPSG13_1P_1024x16` | TRACE |
| `RM_IHPSG13_1P_512x32` | FIFOs and scratch |

Fallback fetch is deterministic round-robin. One issue per engine every 4 cycles when four engines are active. One issue per cycle when a single engine is active and priority is configured. Occupancy in the ISA remains defined in **engine ticks**. The assembler timing contract knows the fetch mode (`FETCH_MODE=PRIVATE` or `FETCH_MODE=RR4`) and multiplies global-cycle WCET accordingly.

The primary lock is four private 256×32 IMEMs. The fallback is legal only after a SPEC note records that precheck forced it. RTL compiles one fetch mode. It does not silently switch.

### 4.3 SRAM behaviour

- Access latency: 1 `clk` from address/enable to data, constrained in SDC from the Liberty model.
- BIST runs on the first `rst_n` after select. `STATUS.BIST_FAIL` sticks if any macro fails. Engines refuse `ENGINE_RUN` while `BIST_FAIL=1`.
- IMEM is undefined at power-up. The host writes every used word of every used bank.
- `ena=0` wipes SRAM. There is no retention.
- Host IMEM writes require the target engine halted (`ENGINE_RUN[e]=0`) or `CORE_RUN=0`.

Bank A and bank B: each engine’s 256-word window is one bank. The second bank lives in the unused half of a deeper mapping only in the fallback 1024×32 organisation (4 engines × 2 banks × 128 words would be too small; fallback banks are 256 words by packing two 512-word halves, or by treating the 1024-word memory as 4 engines × 256 with a shadow copy in the DATA SRAM). **Locked primary banking:** with private 256×32 macros, bank B is a 256-word image held in the DATA SRAM (`512×32` has room for one shadow bank of 256 words plus FIFOs). `SWAP_BANK[e]` exchanges the live IMEM macro contents with that shadow through a halt-time copy, or, when the engine is halted, the host writes bank B into the shadow and `SWAP_BANK` copies shadow→IMEM in 256 cycles. Atomic from the engine’s point of view: the engine is halted for the copy, then `PC=0`. Other engines continue.

If the copy window is unacceptable for a demo, the fallback 2P memory holds both banks and `SWAP_BANK` flips a bank bit in one cycle with no mixed fetch (see §18 formal properties).

**Locked swap semantics, both placements:**

1. Target engine sees `ENGINE_RUN=0` or is force-halted by `SWAP_BANK`.
2. No fetch from a mixed A/B image.
3. After swap: `PC=0`, optional FIFO flush, LINE state reset, `X`/`Y` preserved unless `SWAP_CLEAR_REGS=1`.
4. Other engines keep running.

---

## 5. Pinout, MODE, and pad electrical rules

Pin names in this section are the SPEC lock. `info.yaml` is updated to match before RTL of rev 1.0 is claimed complete.

### 5.1 Dedicated inputs `ui_in[7:0]`

| Pin | Name | Function |
| --- | --- | --- |
| `ui_in[0]` | `PROG_CLK` | Host SPI clock, asynchronous to `clk`, sampled in the `clk` domain |
| `ui_in[1]` | `PROG_MOSI` | Host SPI MOSI |
| `ui_in[2]` | `PROG_CS_N` | Active-low chip select |
| `ui_in[3]` | `CORE_RUN` | `0` = global halt / config. `1` = engines may run if `ENGINE_RUN[e]=1` |
| `ui_in[4]` | `PROTO_IN_0` | Fast protocol input, VBUS sense, or RMII CRS_DV |
| `ui_in[5]` | `PROTO_IN_1` | Fast protocol input or RMII RXD0 |
| `ui_in[6]` | `PROTO_IN_2` | Fast protocol input or RMII RXD1 (rev 0.6 `BANK_SEL_0`) |
| `ui_in[7]` | `PROTO_IN_3` | Fast protocol input (rev 0.6 `BANK_SEL_1`) |

### 5.2 Dedicated outputs `uo_out[7:0]`

| Pin | Name | Function |
| --- | --- | --- |
| `uo_out[0]` | `PROG_MISO` | Host SPI MISO |
| `uo_out[1]` | `IRQ_OUT` | Sticky IRQ, gated by `CTRL.IRQ_EN` |
| `uo_out[2]` | `BUSY` | OR of engines that are running and not in reset |
| `uo_out[3]` | `ERR_FLAG` | Sticky error |
| `uo_out[7:4]` | `DEBUG[3:0]` | Mux: selected engine `PC[3:0]`, TRACE nibble, or DPLL phase nibble |

`DEBUG_SEL` in `CTRL` selects the mux. Reset value shows selected-engine `PC[3:0]`.

### 5.3 Bidirectional protocol bus `uio[7:0]`

Each bit is independently push-pull, open-drain, or High-Z. OE is independent of data.

| `PINMAP.OD[i]` | Mode | Hardware rule |
| --- | --- | --- |
| `0` (reset) | Push-pull | `uio_oe[i]=1` drives `uio_out[i]` 0 or 1. `uio_oe[i]=0` is High-Z. |
| `1` | Open-drain | Hardware **forces pad `uio_out[i]=0`**. OE=1 pulls low. OE=0 releases. External pull-up on the Pmod. |

```
uio_out_pad[i] = PINMAP.OD[i] ? 1'b0 : uio_out_shadow[i]
uio_oe_pad[i]  = uio_oe_shadow[i] & ~CONTENTION_KILL[i] & MODE_OE_MASK[i]
```

I2C, PS/2, and 1-Wire pins set `PINMAP.OD[i]=1`. If microcode writes the data shadow to 1 while OD is set, the pad still sees 0.

After reset, `uio_oe=0`. A later data write is invisible until OE is set.

Contention detector: if two engines assert OE on the same pin, or if an engine drives push-pull 1 while the synchronised pad reads 0 for `CONTEND_CYCLES` (default 3), `ERR_CONTENTION` sticks, both OE bits are killed, and the pad goes High-Z.

### 5.4 MODE register

`MODE[1:0]` replaces dead `BANK_SEL` behaviour.

| MODE | Name | Pad behaviour |
| ---: | --- | --- |
| 0 | `EMU` | Engines drive according to PINMAP |
| 1 | `SNIFF` | `uio_oe` forced 0. TRACE armed. Engines may still run as passive observers if their programs only `IN`/`WAIT` |
| 2 | `MITM` | `uio[3:0]` side A, `uio[7:4]` side B. Splice path enabled |
| 3 | `LOOP` | Internal TX looped to RX for NCO calibration. External `uio_oe=0` unless `LOOP_DRIVE=1` |

Reset MODE is `EMU`. MODE writes require `CORE_RUN=0`.

Reset and deselect: `uio_oe=0`, `PINMAP.OD=0`, TRACE off, engines halted.

### 5.5 Default demo pin map (not a silicon lock)

Programs may remap through PINMAP. Shipped demos use:

| Pin | UART | SPI | I2C | USB LS | RMII | CAN | JTAG |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `uio[0]` | TX | MOSI | SDA | D+ | TXD0 | TX | TCK |
| `uio[1]` | RX | MISO | SCL | D− | TXD1 | RX | TMS |
| `uio[2]` | | SCLK | | | TX_EN | | TDI |
| `uio[3]` | | CS_N | | | RXD0 | | TDO |
| `uio[4]` | | | | | RXD1 | | TRST_N |
| `uio[5]` | | | | | CRS_DV | | |
| `PROTO_IN_0` | | | | VBUS | REF_CLK sense | | |

RMII `REF_CLK` at 50 MHz is supplied by the Pmod oscillator or recovered onto a `PROTO_IN`. The chip does not emit analog Ethernet.

---

## 6. Clock, CDC, NCO, and pads

### 6.1 Clocking

- Single Tiny Tapeout `clk`. Target **60 MHz**. `src/config.json` `CLOCK_PERIOD` becomes `16.667` at implementation time. Custom SDC is required once SRAM macros are present.
- Contest: RP2350 demo clock, 60 MHz is confirmed OK. Pad/mux round trip ~10 ns and ~66 MHz max output are **estimates**, not measurements.
- No second RTL clock. RMII `REF_CLK` is an input, synchronised or used as a data-timed strobe through 2-FF + edge detect, never as a posedge clock for flops.
- All outputs that leave the die are registered on `clk`.

### 6.2 CDC

Every asynchronous input has a 2-FF synchroniser into `clk`:

- `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`
- `CORE_RUN`
- `PROTO_IN[3:0]`
- `uio_in[7:0]`

SPI and engine pin samples use stage 1 of the synchroniser so the posedge sees the same pin value the golden model uses after that edge. Combinational pad observation uses stage 2.

Host constraint: `f_PROG_CLK <= f_clk / 4` → **≤ 15 MHz** at 60 MHz.

`WAIT` samples every `clk`, not only on NCO ticks. A stretched I2C clock or a UART start edge can arrive between ticks.

### 6.3 Fractional NCO (per engine)

32-bit accumulator. Each `clk`, `phase <= phase + INC`. A tick occurs on overflow.

```
INC = round(2^32 * f_tick / f_clk)
```

Baud error is below 0.01 % from 9600 baud to 3 Mbaud at 60 MHz for rates whose tick divides the pad path. USB LS 1.5 Mbit/s: 40 clocks per bit at 60 MHz, `INC` exact for a 1.5 MHz tick. SPI SCLK is typically tick/2 via side-set.

`MODE=LOOP` calibration: TRACE measures the real period, the host adjusts `INC`, the UI displays ppm.

10BASE-T ±100 ppm: the RP2350 crystal on the measured Tiny Tapeout board was about +92 ppm. That is marginal. The Pmod documents a dedicated oscillator when compliance is claimed. Pad mux adds a few nanoseconds of output jitter.

USB LS: 40 clk/bit at 60 MHz is comfortable. Bare Manchester 10 Mbit/s at 60 MHz is 3 samples per half-bit — secondary demo. Primary 10 Mbit path is RMII through a Pmod PHY.

### 6.4 No internal PLL

An internal PLL is contest-legal if precheck passes. LUMEN-4 does not need one. Digital NCO and DPLL are sufficient and formalisable.

---

## 7. System architecture

### 7.1 Blocks

| Block | Role |
| --- | --- |
| `sync_2ff` | CDC for all async pads |
| `spi_slave` | Mode 0 host port, 32-bit register frames, 48-bit wide frames, burst |
| `imem_bank` ×4 | Private 256×32 SRAM + host port while engine halted |
| `engine` ×4 | Fetch, occupancy, ISA, NCO, stack, IRQ |
| `line` ×4 | CRC, stuff, line code, DPLL attach |
| `fifo_sram` | 512×32 data SRAM: TX/RX, splice, histograms |
| `pin_fabric` | PINMAP, OD clamp, OE merge, contention |
| `trace` | Cycle counter, triggers, RLE, 1024×16 SRAM |
| `sniff` | Histograms and classifier results |
| `io_mux` | `uo_out` pack, DEBUG mux, MODE masks |

### 7.2 Data flow

1. Host writes IMEM, PINMAP, NCO, LINECFG, MODE while the relevant engines are halted.
2. `CORE_RUN=1` and `ENGINE_RUN[e]=1`: engine `e` fetches `IMEM[PC]`.
3. LINE may transform `OUT`/`IN` bits before the pin fabric.
4. Pin fabric merges engine requests. Contention fails closed.
5. `PUSH` writes the engine RX FIFO. Host `POP_RX[e]` reads it.
6. Host `PUSH_TX[e]` feeds `PULL`.
7. TRACE records pad transitions regardless of MODE, when armed.
8. SNIFF histograms update only in `MODE=SNIFF` or when `SNIFF_ALWAYS=1`.

### 7.3 Fetch (primary)

Each engine has a private 1P SRAM. Host and engine share the port through a halt mux: engine owns the port while running; host owns it while that engine is halted. One instruction per engine tick. No round-robin.

NCO tick is the engine timebase. If `INC` is such that ticks are many clocks apart, fetch still occurs on the tick, and `WAIT` continues to sample every `clk` between ticks.

### 7.4 DATA SRAM map (512×32)

| Region | Words | Contents |
| --- | ---: | --- |
| TX FIFO engine 0..3 | 4 × 16 | Host → engine |
| RX FIFO engine 0..3 | 4 × 16 | Engine → host |
| Splice FIFO 0→1 and 1→0 | 2 × 16 | MITM |
| Bank-B shadow | 256 | One halted engine’s alternate image; multiplexed, not four simultaneous shadows |
| SNIFF histograms | 8 pins × 16 bins | 32-bit saturating counts, packed |
| Scratch / classifier | remainder | Pulse min/max/median, scores |

FIFO depth **16 × 32-bit per engine per direction** is locked. USB LS packets are at most 8 data bytes. Ethernet is cut-through: the MAC engine emits RMII symbols as they are produced. A 1518-byte store-and-forward buffer is refused. Area cannot buy it.

Only one bank-B shadow exists. Concurrent preloading of four B banks requires sequential host loads. `SWAP_BANK` names the engine whose IMEM is exchanged with the shadow.

### 7.5 IRQ mesh

Eight flags. An engine `IRQ SET` writes a flag. Any engine `WAIT FLAG` or `JMP FLAG` observes it. There is no CPU interrupt. Host `IRQ_OUT` is the OR of engine sticky IRQs, TRACE trigger, SNIFF done, and ERR, gated by `CTRL`.

---

## 8. Engine microarchitecture

### 8.1 Registers (per engine)

| Register | Width | Reset | Role |
| --- | ---: | --- | --- |
| `PC` | 8 | 0 | Instruction address 0..255. Wraps 255→0 |
| `OSR` | 32 | 0 | Output shift register |
| `ISR` | 32 | 0 | Input shift register |
| `X` | 32 | 0 | Scratch |
| `Y` | 32 | 0 | Scratch |
| `T` | 16 | 0 | WAIT timeout in engine ticks |
| `NCO_INC` | 32 | 0 | Fractional tick increment. 0 means tick every `clk` |
| `NCO_PHASE` | 32 | 0 | Accumulator |
| `PINCTRL` | 32 | 0 | OUT base, IN base, SET base, SIDESET base and count |
| `EXECCTRL` | 32 | 0 | SIDE_EN, autopush/pull, wrap, JMP_PIN |
| `SHIFTCTRL` | 32 | 0 | Shift directions, thresholds, autopull/push enables |
| `LINECFG` | 32 | 0 | Line code, stuff threshold, DPLL enable, CRC attach |
| `CRCPOLY` | 32 | 0 | CRC polynomial |
| `CRCSEED` | 32 | 0 | CRC seed / remainder |
| `OSR_COUNT` | 6 | 0 | Bits remaining in OSR, 0..32 |
| `ISR_COUNT` | 6 | 0 | Bits accumulated in ISR, 0..32 |
| `STACK` | 4 × 8 | 0 | Call return addresses |
| `SP` | 3 | 0 | Stack pointer, 0..4 |
| `FLAGS_SEEN` | 8 | 0 | Last WAIT timeout / stuff / CRC sticky per engine |

### 8.2 Occupancy (locked)

Occupancy is counted in **engine ticks** unless noted.

| Instruction | Occupancy |
| --- | --- |
| `SET` `JMP` `IRQ` `PUSH` `PULL` `NOP` `MOV` `ALU` `CRC` `TRACE` `CALL` `RET` `BARRIER` `FAULT` `DJNZ` | 1 action tick, then DELAY |
| `IN` `OUT` `LINE` | COUNT ticks, then DELAY |
| `STUFF` | COUNT logical bits, plus inserted stuff bits, then DELAY |
| `WAIT` | Stall every `clk` until match or timeout; then DELAY ticks |
| Blocking `PULL` / autopull stall | Does not count toward DELAY. DELAY starts after the fill |
| `SWAP_BANK` | Engine halted; not an ISA instruction |

After action + DELAY, `PC` advances to `PC+1` or the jump/call target.

`DELAY = instr[26:22]`, range 0..31 ticks. If `EXECCTRL.SIDE_EN=1`, side-set is applied on the first action cycle from `instr[21:17]`. DELAY and SIDESET are independent fields.

Side-set updates `SIDE_COUNT` pins starting at `SIDESET_BASE`, using the SIDESET bits as pin values. Side-set does not change OE unless `EXECCTRL.SIDE_OE=1`, in which case SIDESET bits write OE and the matching data shadows are forced 0 (open-drain friendly).

### 8.3 Shift and autopush / autopull

`SHIFTCTRL` selects left or right shift for IN and OUT independently. Reset: OUT shifts left (MSB first), IN shifts left (first sample ends in bit 0 after one bit, matching rev 0.6 `ISR <= {ISR[30:0], sample}` extended to 32 bits).

Autopull: if enabled and `OSR_COUNT` falls below threshold 1..32, the engine pulls from TX FIFO as if `PULL BLOCK` ran, without an instruction. Autopush: if enabled and `ISR_COUNT` reaches threshold, the engine pushes RX FIFO and clears ISR.

Threshold 0 is illegal and saturates to 1 when the enable bit is set.

### 8.4 Wrap

`EXECCTRL.WRAP_BOTTOM` and `WRAP_TOP` define a hardware loop. After executing `WRAP_TOP`, `PC` becomes `WRAP_BOTTOM` unless a taken jump redirects. Reset wrap is the full 0..255 window.

### 8.5 Halt behaviour

When `ENGINE_RUN[e]` falls, the engine freezes `PC`. Default pad policy: pins owned by that engine go High-Z (`HALT_HOLD=0`). `HALT_HOLD=1` keeps shadows. Reset default is High-Z, which is the safe multi-protocol policy.

`CORE_RUN=0` halts every engine.

---

## 9. LINE datapath

LINECFG is per engine. Host `WRITE_LINECFG` or ISA `LINE CFG` updates it. Protocol programs load constants. RTL does not hardcode USB, CAN, or Ethernet polynomials.

### 9.1 CRC / LFSR

| Field | Meaning |
| --- | --- |
| `CRC_WIDTH` | 5..32. Values outside saturate to 5 or 32 |
| `CRCPOLY` | Polynomial, LSB = x^0 term omitted as usual; width bits used |
| `CRCSEED` | Initial remainder |
| `REFIN` | Reflect each input byte/bit group |
| `REFOUT` | Reflect remainder before final XOR |
| `XOROUT` | Final XOR |
| `CRC_BITORDER` | Feed OSR MSB-first or LSB-first |

`CRC RESET` loads `CRCSEED` into the remainder.  
`CRC STEP COUNT` consumes COUNT bits from OSR (OSR shifts, COUNT as IN/OUT) and updates the remainder. Occupancy COUNT ticks.  
`CRC READ` writes the remainder, optionally reflected and XOR’d, into ISR or X.  
`CRC CHECK` sets `CRC_OK` if the consumed trailer matches.

USB, CAN, and Ethernet programs load the published polynomials. A custom polynomial is the same path.

### 9.2 Line coder

`LINE.MODE`:

| Value | Code | Pad symbols per logical bit |
| ---: | --- | --- |
| 0 | NRZ | 1 |
| 1 | NRZI | 1, invert on logical 0 (USB) or as configured by `NRZI_INV0` |
| 2 | Manchester | 2 half-bits |
| 3 | Differential Manchester | 2 half-bits |
| 4 | PWM | 2 phases, duty from `PWM_T0` / `PWM_T1` |
| 5..7 | Reserved, treated as NRZ |

`LINE OUT COUNT` takes COUNT logical bits from OSR and emits the encoded waveform on the OUT pin group. Occupancy is COUNT engine ticks; Manchester/PWM use two NCO phases per tick by temporarily doubling the tick rate for that instruction, or by requiring the program to set NCO to the half-bit rate. **Locked:** Manchester and PWM require the engine NCO to be programmed at the half-symbol rate. Occupancy is then 2×COUNT ticks.

`LINE IN COUNT` samples encoded symbols, writes logical bits into ISR, and sets `LINE_ERR` on illegal Manchester pairs.

### 9.3 Bit stuff

`STUFF.THRESH` = N, range 2..15. Reset 0 means stuffing disabled.

`STUFF OUT COUNT` emits COUNT logical bits from OSR, inserting an inverse bit after N identical transmitted bits. The inserted bit itself counts toward the next run.

`STUFF IN COUNT` samples COUNT logical bits, dropping stuff bits, raising `STUFF_ERR` if a run of N is not followed by the inverse.

USB programs set N=6. CAN programs set N=5. A future protocol sets another N.

### 9.4 DPLL

Enabled by `LINECFG.DPLL_EN`. Inputs: pin pair `DPLL_P` / `DPLL_N` from PINCTRL, or a single Manchester pin.

The DPLL oversamples the synchronised pins every `clk`. A digital loop tracks edges and produces:

- `BIT_STROBE` — one `clk` pulse at the recovered bit centre
- `SE0` — both pins low (USB)
- `K` / `J` — USB LS line states
- `PHASE_ERR` — signed phase error, visible on DEBUG and readable by `READ_REG`
- `DPLL_LOCK` — sticky after 8 consecutive consistent edges, cleared by SE0 longer than a programmed width or by LINECFG rewrite

`WAIT BIT_STROBE` stalls until the strobe. USB programs recover the device or host clock this way. The local NCO remains available for transmit.

Lock target: DPLL lock in fewer than 8 bits of USB sync (`KJKJKJKK` or the LS sync pattern).

### 9.5 What LINE is not

LINE does not parse USB tokens, Ethernet preambles, or CAN arbitration. Those remain microcode, possibly using `CALL` libraries. LINE does not own pins except through the engine’s ordinary OUT path.

---

## 10. TRACE, SNIFF, MITM, LOOP

### 10.1 TRACE record

Logical event: `{t[23:0], pins[15:0]}`. SRAM is 1024×16, so each event occupies three words. **Locked packing:**

| Word | Bits | Field |
| --- | --- | --- |
| 0 | `[15:0]` | `t[15:0]` |
| 1 | `[15:8]` | `t[23:16]` |
| 1 | `[7:0]` | `pins[15:8]` |
| 2 | `[15:0]` | `pins[7:0]` in `[7:0]`, `[15:8]` reserved 0 |

`pins[15:0] = {PROTO_IN[3:0], CONTENTION, TRACE_MARK, uio_oe[1:0], uio_in[7:0]}` in the default map. `TRACE_WIDE=1` replaces the reserved byte with `{uio_oe[7:0]}` and stores OE in word 2 `[15:8]`.

`t` is the low 24 bits of the 32-bit cycle counter. Software unwraps with the high bits read from `TRACE_TIME`.

Capacity: 341 events. RLE mode stores a single `{delta[15:0]}` word when no watched pin moves for longer than `RLE_MIN`, extending effective depth toward 2048 idle-aware events.

### 10.2 Triggers

`TRACE_TRIG` selects:

- rising/falling/any edge on a pin mask
- pin pattern match
- selected engine `PC == TRACE_PC`
- `STUFF_ERR`, `CRC` fail, engine IRQ, WAIT timeout
- immediate arm

Pre-trigger depth is 16 events when SRAM space allows.

### 10.3 Dump

- `POP_TRACE` returns one 16-bit SRAM word per SPI frame, auto-increment.
- Stream mode: `DEBUG_SEL=TRACE` emits nibbles. Host must keep up or read `TRACE_OVF`.
- Overflow sets `ERR_TRACE` and stops capture unless `TRACE_WRAP=1`.

### 10.4 SNIFF classifier

On-chip, per watched pin:

- 16-bin log-ish pulse width histogram, saturating 16-bit counts (packed in DATA SRAM)
- min, max, running median estimate
- idle level
- edge count

Cross-correlation is computed on the host from TRACE for the full matrix. On-chip correlation is limited to the four strongest pin pairs, reported as lag and score. This keeps the classifier inside the logic budget.

Classifier output registers:

| Field | Meaning |
| --- | --- |
| `SNIFF_CLASS` | 0 unknown, 1 UART, 2 SPI, 3 I2C, 4 USB LS, 5 CAN, 6 JTAG, 7 clock-only, 8 Manchester |
| `SNIFF_PINS` | TX/RX or CLK/DATA candidates |
| `SNIFF_BAUD` | Estimated bit rate in Hz, 32-bit |
| `SNIFF_SCORE` | 0..255 |
| `SNIFF_FLAGS` | polarity, OD, SE0 seen, start-bit seen |

The classifier **proposes**. It never loads IMEM by itself. The host accepts or ignores.

### 10.5 MITM splice

When `MODE=MITM`:

- Engines 0 and 1 are the default pair. `MITM_MAP` may reassign.
- Side A pins default `uio[3:0]`, side B `uio[7:4]`.
- A program on engine 0 samples A and `PUSH`es the splice FIFO.
- Engine 1 `PULL`s the splice FIFO and drives B, optionally after `FAULT`.
- Reverse direction uses the second splice FIFO and engines 2 and 3, or the same pair in a dual-role program if the protocol is half-duplex.

Splice latency is measured by TRACE as the cycle delta between the A-side edge and the B-side re-drive.

### 10.6 FAULT operations

| `FAULT.OP` | Effect |
| ---: | --- |
| 0 | Flip bit `INDEX` of the next splice word |
| 1 | Drop the next splice word |
| 2 | Stretch: delay re-drive by `DELAY_CYC` clocks |
| 3 | Force SE0 on the USB pin pair for `DELAY_CYC` clocks |
| 4 | Force NACK: open-drain pull of the ACK bit slot |
| 5 | XOR CRC remainder with `INDEX` mask on next `CRC READ` |
| 6 | I2C clock stretch: hold SCL low for `DELAY_CYC` |
| 7 | SPI CS glitch: deassert CS for `DELAY_CYC` clocks |
| 8..15 | Reserved, raise ERR |

`FAULT` arms one shot or `FAULT.REPEAT`. It is microcode. New glitches that fit these ops need no RTL.

### 10.7 LOOP

`MODE=LOOP` connects each engine’s OUT group back to its IN group internally for NCO calibration. TRACE still sees the internal loop pins. External pads stay High-Z unless `LOOP_DRIVE=1`.

---

## 11. Instruction set architecture (ISA — 32-bit)

### 11.1 Word layout

```
31    27 26    22 21    17 16                               0
+-------+--------+--------+--------------------------------+
| OPCODE| DELAY  | SIDESET|            OPERANDS            |
|  5b   |   5b   |   5b   |              17b               |
+-------+--------+--------+--------------------------------+
```

| Field | Bits | Meaning |
| --- | --- | --- |
| `OPCODE` | `[31:27]` | 32 opcode slots |
| `DELAY` | `[26:22]` | Extra NCO ticks after the action, 0..31 |
| `SIDESET` | `[21:17]` | Side-set pin values. Applied only if `EXECCTRL.SIDE_EN=1` |
| `OPERANDS` | `[16:0]` | Opcode-specific |

If `SIDE_EN=0`, hardware ignores `SIDESET`. The assembler writes 0.

Illegal opcodes raise `ERR_ISA` and execute as `NOP` with the encoded DELAY.

### 11.2 Opcode map

| OPCODE | Mnemonic | Summary |
| ---: | --- | --- |
| `0x00` | `JMP` | Conditional jump |
| `0x01` | `WAIT` | Stall until source matches polarity, or timeout |
| `0x02` | `IN` | Shift pins or registers into ISR |
| `0x03` | `OUT` | Shift OSR onto pins, OE, or registers |
| `0x04` | `PUSH` | ISR → RX FIFO or splice FIFO |
| `0x05` | `PULL` | TX FIFO or splice FIFO → OSR |
| `0x06` | `MOV` | Register move |
| `0x07` | `SET` | Immediate set pins, OE, X/Y low bits, PINCTRL fields |
| `0x08` | `IRQ` | Flags, host IRQ, FIFO clear |
| `0x09` | `NOP` | Delay / side-set only |
| `0x0A` | `CRC` | Reset, step, read, check |
| `0x0B` | `LINE` | Encode/decode COUNT bits, or write LINECFG nibble |
| `0x0C` | `STUFF` | Stuff or destuff COUNT logical bits |
| `0x0D` | `FAULT` | Arm a MITM fault |
| `0x0E` | `CALL` | Push PC+1, jump |
| `0x0F` | `RET` | Pop PC |
| `0x10` | `ALU` | X/Y arithmetic and logic |
| `0x11` | `BARRIER` | Wait until selected engines reach this PC tag |
| `0x12` | `TRACE` | Software TRACE mark or arm |
| `0x13` | `DJNZ` | Decrement X or Y and jump if not zero |
| `0x14`–`0x1F` | reserved | `ERR_ISA`, NOP occupancy |

### 11.3 `JMP` — `OPCODE=0x00`

```
16 13 12  8 7      0
 COND  RSV  ADDR
  4b    5b   8b
```

| COND | Name | Taken when |
| ---: | --- | --- |
| 0 | `ALWAYS` | Always |
| 1 | `X_ZERO` | `X==0` |
| 2 | `Y_ZERO` | `Y==0` |
| 3 | `PIN_HIGH` | pin `JMP_PIN` == 1 |
| 4 | `PIN_LOW` | pin `JMP_PIN` == 0 |
| 5 | `OSR_EMPTY` | `OSR_COUNT==0` |
| 6 | `FLAG` | IRQ flag `JMP_FLAG` set |
| 7 | `TIMEOUT` | last WAIT ended by timeout |
| 8 | `ISR_FULL` | `ISR_COUNT==32` or autopush threshold reached |
| 9 | `TX_NOT_EMPTY` | TX FIFO has a word |
| 10 | `BIT_STROBE` | DPLL strobe currently high |
| 11 | `CRC_OK` | last CRC check passed |
| 12 | `STUFF_ERR` | stuff error sticky |
| 13 | `LINE_ERR` | line decode error sticky |
| 14 | `ALU_Z` | last ALU result zero |
| 15 | `NOT_FLAG` | IRQ flag `JMP_FLAG` clear |

Taken: `PC <= ADDR`. Not taken: `PC+1`. DELAY runs after the decision. RSV written 0.

`JMP_PIN` uses the WAIT pin map. Reset `JMP_PIN=0`.

### 11.4 `WAIT` — `OPCODE=0x01`

```
16  15    11 10     9     8 7     0
POL   SRC   TO_EN  CLR_TO  RSV  (timeout from T if TO_EN)
```

| SRC | Source |
| ---: | --- |
| 0–7 | `uio_in[0..7]` |
| 8–11 | `PROTO_IN[0..3]` |
| 12 | `BIT_STROBE` |
| 13 | IRQ flag `JMP_FLAG` |
| 14 | TX FIFO not empty |
| 15 | RX FIFO not full |
| 16 | `SE0` |
| 17 | `DPLL_LOCK` |
| 18 | splice FIFO not empty |
| 19 | `CRC_OK` |
| 20–31 | reserved, read as 0 |

Stall while sampled source ≠ POL. Sample every `clk`. If `TO_EN=1`, decrement a tick counter loaded from `T` on WAIT entry. Timeout ends the stall, sets engine `TIMEOUT` sticky, and continues. A hung WAIT cannot freeze the instrument forever unless the program sets `T=0` and `TO_EN=0`.

`T=0` and `TO_EN=1` means timeout immediately if the source does not already match.

### 11.5 `IN` — `OPCODE=0x02`

```
16     15    11 10   7 6     3 2  0
SHIFT   COUNT   SRC   PINBASE  RSV
```

`COUNT=0` means 32. `COUNT` 1..31 as written.

| SRC | Meaning |
| ---: | --- |
| 0 | `COUNT` pins starting at `PINBASE`, first pin is the first sample |
| 1 | single pin `PINBASE`, sampled COUNT times |
| 2 | `PROTO_IN[PINBASE[1:0]]`, sampled COUNT times |
| 3 | ISR rotate |
| 4 | X |
| 5 | Y |
| 6 | zeros |
| 7 | OSR |
| 8 | CRC remainder low bits |
| 9 | splice FIFO word into ISR (COUNT ignored, full 32) |
| 10–15 | reserved, sample 0 |

`SHIFT=0`: left shift, `ISR <= {ISR[30:0], sample}` per bit.  
`SHIFT=1`: right shift, `ISR <= {sample, ISR[31:1]}` per bit.

Pin group IN samples all COUNT pins on the same tick, then shifts them in PINBASE order. Occupancy: SRC 0 takes 1 tick for the parallel sample, then DELAY. SRC 1 takes COUNT ticks.

### 11.6 `OUT` — `OPCODE=0x03`

Same COUNT and SHIFT layout as IN.

| DST | Meaning |
| ---: | --- |
| 0 | COUNT pins starting at PINBASE |
| 1 | single pin PINBASE, COUNT bits serially |
| 2 | OE of COUNT pins starting at PINBASE; matching data shadows forced 0 |
| 3 | OE of single pin, COUNT serial updates |
| 4 | X |
| 5 | Y |
| 6 | ISR |
| 7 | null, OSR still shifts |
| 8 | CRC remainder load from OSR |
| 9–15 | reserved, same as DST 1 |

`SHIFT=0`: drive `OSR[31]`, then `OSR <= {OSR[30:0], 1'b0}`.  
`SHIFT=1`: drive `OSR[0]`, then `OSR <= {1'b0, OSR[31:1]}`.

Data destinations do not set OE. After OSR is exhausted, `OSR_COUNT=0`. A successful PULL refills.

### 11.7 `PUSH` — `OPCODE=0x04`

```
16  15  14  13 12     0
IF  CLR SPLICE  RSV
```

- Success: write ISR to the engine RX FIFO, or to the splice FIFO if `SPLICE=1`.
- `IF=1` and ISR threshold not reached: skip, no ERR.
- FIFO full: `ERR_FIFO`, no overwrite, PC advances after DELAY.
- `CLR=1`: clear ISR and `ISR_COUNT` after success.

### 11.8 `PULL` — `OPCODE=0x05`

```
16  15     14 13     0
BLK SPLICE  RSV
```

- Success: `OSR <=` popped word, `OSR_COUNT <= 32`.
- Non-blocking empty: `OSR <= 0`, ERR, `OSR_COUNT <= 0`.
- Blocking empty: stall until a word arrives. DELAY starts after the pop.
- `SPLICE=1` uses the splice FIFO.

### 11.9 `MOV` — `OPCODE=0x06`

```
16    13 12     9 8      5 4  0
 DEST    SRC    OP     RSV
```

Sources and destinations: `X`, `Y`, `OSR`, `ISR`, `T`, `PC`, `CRC`, `PINS` (sampled 8-bit `uio_in`), `NULL`, `STATUS_E`.

`OP`: copy, invert, bit-reverse, byte-reverse.

### 11.10 `SET` — `OPCODE=0x07`

```
16    13 12     8 7     0
 DEST    DATA5   DATA8
```

DATA is `{DATA5, DATA8}` low 8 bits primarily; 5-bit immediates use DATA5.

| DEST | Effect |
| ---: | --- |
| 0 | `uio_out` shadow of owned pins, low 8 bits of DATA, masked by ownership |
| 1 | `uio_oe` shadow, same mask; matching data shadows forced 0 |
| 2 | `X[7:0] <= DATA8`, upper bits unchanged |
| 3 | `Y[7:0] <= DATA8` |
| 4 | `X[15:8] <= DATA8` |
| 5 | `Y[15:8] <= DATA8` |
| 6 | `JMP_PIN <= DATA[3:0]` |
| 7 | poke: pin index `DATA[2:0]`, value `DATA[3]`; OE unchanged |
| 8 | `T[7:0] <= DATA8` |
| 9 | `T[15:8] <= DATA8` |
| 10 | `PINCTRL` byte select `DATA5[1:0]`, value `DATA8` |
| 11–15 | reserved, ERR |

Full 32-bit `X`/`Y` preload uses host `WRITE_X` / `WRITE_Y` while halted, or `MOV`/`PULL`.

### 11.11 `IRQ` — `OPCODE=0x08`

```
16  15  14  12 11     0
SET CLR  IDX    RSV
```

| IDX | Event |
| ---: | --- |
| 0 | Host IRQ sticky |
| 1 | `ERR_FLAG` set/clear |
| 2 | Clear RX FIFO |
| 3 | Clear TX FIFO |
| 4 | Clear host IRQ sticky |
| 5 | Set/clear inter-engine flag `IDX_FLAG` in RSV/SET data |
| 6 | Clear splice FIFOs |
| 7 | TRACE software trigger |

If both SET and CLR: CLR wins. Both 0: NOP.

Inter-engine flag index is `instr[11:9]` when IDX=5.

### 11.12 `NOP` — `OPCODE=0x09`

No architectural state change. DELAY and optional side-set apply. Encoding with DELAY=0 and SIDESET=0 is `32'h4800_0000`.

### 11.13 `CRC` — `OPCODE=0x0A`

```
16  14 13     9 8     0
 OP    COUNT    RSV
```

| OP | Action |
| ---: | --- |
| 0 | RESET remainder to seed |
| 1 | STEP COUNT bits from OSR |
| 2 | READ remainder into ISR |
| 3 | CHECK: compare next COUNT bits to remainder, set CRC_OK |
| 4 | READ into X |
| 5–7 | reserved |

### 11.14 `LINE` — `OPCODE=0x0B`

```
16  15  14    10 9     5 4    0
DIR CFG   MODE    COUNT   RSV
```

- `CFG=1`: write `MODE` into LINECFG line-code field. COUNT ignored.
- `CFG=0`, `DIR=0`: `LINE OUT COUNT` encoded from OSR.
- `CFG=0`, `DIR=1`: `LINE IN COUNT` decoded into ISR.

### 11.15 `STUFF` — `OPCODE=0x0C`

```
16  15     10 9     5 4  0
DIR  THRESH   COUNT  RSV
```

`THRESH=0` uses LINECFG stuff threshold. `DIR=0` stuff-out, `DIR=1` destuff-in.

### 11.16 `FAULT` — `OPCODE=0x0D`

```
16    13 12     8 7     0
 OP     INDEX   DELAY_CYC
```

See §10.6. `DELAY_CYC` is in `clk` cycles, 0..255.

### 11.17 `CALL` / `RET`

`CALL`: operands `[7:0]=ADDR`. If `SP<4`, stack[`SP`]<=`PC+1`, `SP++`, `PC<=ADDR`. If `SP==4`, `ERR_STACK`, PC advances, no jump.

`RET`: if `SP>0`, `SP--`, `PC<=stack[SP]`. If `SP==0`, `ERR_STACK`, PC advances.

Libraries: I2C START/STOP, USB token, CAN CRC trailer. 256-word IMEM makes libraries real. 32-word IMEM forbade them.

### 11.18 `ALU` — `OPCODE=0x10`

```
16    12 11    9 8    6 5  0
 OP     DST    SRC   IMM6
```

DST/SRC: X, Y, OSR, ISR.  
OP: ADD, SUB, AND, OR, XOR, LSL, LSR, CMP.  
If `SRC=IMM`, the other operand is zero-extended IMM6.  
`ALU_Z` updates. No carry flag in rev 1.0; `CMP` writes `ALU_Z` on equality.

No hardware multiplier. No divider.

### 11.19 `BARRIER` — `OPCODE=0x11`

Operands: engine mask `[3:0]`, tag `[11:4]`. The engine stalls until every engine in the mask that is running has executed a `BARRIER` with the same tag. Timeout uses `T` if `TO_EN` operand bit is set. Used to align MITM pairs and multi-engine SPI.

### 11.20 `TRACE` — `OPCODE=0x12`

```
16  15 14     8 7     0
ARM MARK  USER    RSV
```

Inserts a software mark into the TRACE stream `{t, 0xF0, USER}` so the UI can align decode to microcode.

### 11.21 `DJNZ` — `OPCODE=0x13`

```
16  15     8 7     0
YSEL  RSV   ADDR
```

`YSEL=0`: test `X!=0`; if true, `X<=X-1`, `PC<=ADDR`; else `PC+1`.  
`YSEL=1`: same on `Y`.

DJNZ order matches rev 0.6: test, then decrement, then jump. Not-taken leaves the register at 0.

### 11.22 Occupancy and side-set interaction

Side-set fires on the first cycle of the action. For COUNT instructions, pins in SIDESET update on the first bit time and hold unless the instruction itself drives those pins. Assembler rejects a program that side-sets a pin the same instruction also OUTs, unless `EXECCTRL.SIDE_OUT_OK=1`.

### 11.23 Illegal and reserved

Reserved encodings raise no error unless listed as ERR above. Assembler writes RSV fields as 0. Hardware ignores RSV unless a section says otherwise.

---

## 12. Host SPI

### 12.1 Physical layer

| Parameter | Value |
| --- | --- |
| Role | Slave |
| Pins | `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`, `PROG_MISO` |
| RTL clock | `clk` only |
| Mode | SPI Mode 0, CPOL=0, CPHA=0 |
| Bit order | MSB first |
| Max `PROG_CLK` | `f_clk / 4` |
| Register frame | 32 bits while `CS_N` low |
| Wide frame | 48 bits |
| Burst | `CS_N` stays low; 32-bit header, then 32-bit words |

If `CS_N` rises before a complete register or wide frame, the partial frame is discarded. Burst ends on `CS_N` rise; a trailing partial word is discarded.

### 12.2 Register frame (32-bit)

```
31        24 23        16 15              0
+-----------+------------+----------------+
|    CMD    |    ADDR    |      DATA      |
+-----------+------------+----------------+
```

### 12.3 Wide frame (48-bit)

```
47        40 39        32 31                     0
+-----------+------------+-----------------------+
|    CMD    |    ADDR    |         DATA          |
+-----------+------------+-----------------------+
```

Used for `WRITE_IMEM`, `WRITE_NCO`, `WRITE_X`, `WRITE_Y`, `WRITE_LINECFG`, `WRITE_CRC`, `WRITE_PINMAP`.

### 12.4 MISO timing

During frame N the slave shifts out the response prepared at the end of frame N−1, or 0 after reset. Response for a 32-bit frame:

```
[31:24] RESP_CODE | [23:16] RESP_ADDR | [15:0] RESP_DATA
```

Wide reads return 48 bits: `{RESP_CODE, RESP_ADDR, RESP_DATA32}`.

Success: `RESP_CODE` echoes CMD. Error: `RESP_CODE=0xFF`, `RESP_DATA={8'b0, STATUS}`.

The first frame after reset returns 0. Hosts issue a dummy frame.

### 12.5 Command map

| CMD | Name | Frame | Halt required | Action |
| ---: | --- | --- | --- | --- |
| `0x00` | `STATUS` | 32 | no | Return STATUS |
| `0x01` | `WRITE_IMEM` | 48 | target engine | Write DATA32 at IMEM_PTR, increment |
| `0x02` | `READ_IMEM` | 32 | no | Capture word for next response, increment |
| `0x03` | `SET_IMEM_PTR` | 32 | target engine | `IMEM_PTR <= DATA[7:0]`, engine in ADDR[1:0] |
| `0x04` | `BURST_WRITE_IMEM` | burst | target engine | Header then 32-bit words |
| `0x05` | `BURST_READ_IMEM` | burst | no | Header then MISO words |
| `0x06` | `PUSH_TX` | 48 | no | ADDR[1:0]=engine, DATA32 to TX FIFO |
| `0x07` | `POP_RX` | 32 | no | ADDR[1:0]=engine, pop RX |
| `0x08` | `WRITE_CTRL` | 32 | no | CTRL |
| `0x09` | `READ_REG` | 32 | no | ADDR selects register, engine in DATA[1:0] on previous SET_ENGINE or ADDR[7:2] |
| `0x0A` | `SOFT_RESET` | 32 | no | Magic `0xA5A5` |
| `0x0B` | `WRITE_X` | 48 | target engine | X |
| `0x0C` | `WRITE_Y` | 48 | target engine | Y |
| `0x0D` | `WRITE_NCO` | 48 | target engine | NCO_INC |
| `0x0E` | `WRITE_PINMAP` | 48 | `CORE_RUN=0` | PINMAP word |
| `0x0F` | `SET_MODE` | 32 | `CORE_RUN=0` | MODE |
| `0x10` | `WRITE_ENGINE_RUN` | 32 | no | `ENGINE_RUN[3:0] = DATA[3:0]` |
| `0x11` | `SWAP_BANK` | 32 | target engine | Atomic bank swap |
| `0x12` | `WRITE_BANKSEL` | 32 | target engine | Select A/B load target |
| `0x13` | `ARM_TRACE` | 32 | no | Arm / disarm |
| `0x14` | `POP_TRACE` | 32 | no | Next TRACE SRAM word |
| `0x15` | `READ_SNIFF` | 32 | no | Classifier field by ADDR |
| `0x16` | `WRITE_LINECFG` | 48 | target engine | LINECFG |
| `0x17` | `WRITE_CRC` | 48 | target engine | ADDR 0 poly, 1 seed |
| `0x18` | `WRITE_T` | 32 | target engine | Timeout register |
| `0x19` | `SET_ENGINE` | 32 | no | Default engine for subsequent cmds |
| `0x1A` | `WRITE_EXEC` | 48 | target engine | EXECCTRL / SHIFTCTRL by ADDR |
| `0x1B` | `BIST_START` | 32 | `CORE_RUN=0` | Re-run SRAM BIST |
| `0x1C`–`0xFE` | reserved | — | — | ERR |
| `0xFF` | error code | — | — | Not a command |

`READ_REG` ADDR map (engine selected):

| ADDR | Register |
| ---: | --- |
| 0 | STATUS |
| 1 | CTRL |
| 2 | PC |
| 3 | X low 16 / use wide read path for full 32 via two addresses 3 and 4 |
| 4 | X high 16 |
| 5 | Y low 16 |
| 6 | Y high 16 |
| 7 | OSR low 16 |
| 8 | OSR high 16 |
| 9 | ISR low 16 |
| 10 | ISR high 16 |
| 11 | NCO_INC low 16 |
| 12 | NCO_INC high 16 |
| 13 | LINECFG low 16 |
| 14 | CRC remainder low 16 |
| 15 | T |
| 16 | PINMAP byte for this engine |
| 17 | MODE / ENGINE_RUN / FETCH_MODE |
| 18 | TRACE_TIME low 16 |
| 19 | SNIFF_SCORE / CLASS |
| 20 | DPLL phase |
| 21 | ISR_COUNT / OSR_COUNT |
| 22 | FLAGS |
| other | ERR |

### 12.6 Burst header

`BURST_WRITE_IMEM` header is a 32-bit register-format word: `CMD=0x04`, `ADDR[1:0]=engine`, `DATA[7:0]=start pointer`, `DATA[15:8]=count` (0 means 256). Subsequent 32-bit beats are instruction words. Pointer wraps 255→0. Count words are written.

### 12.7 STATUS

**STATUS[15:0]:**

| Bit | Name |
| ---: | --- |
| 0 | TX_EMPTY selected engine |
| 1 | TX_FULL |
| 2 | RX_EMPTY |
| 3 | RX_FULL |
| 4 | BUSY |
| 5 | IRQ sticky, pre-gate |
| 6 | ERR |
| 7 | CORE_RUN synchronised |
| 8 | BIST_FAIL |
| 9 | BIST_DONE |
| 10 | TRACE_ARMED |
| 11 | TRACE_OVF |
| 12 | SNIFF_DONE |
| 13 | DPLL_LOCK selected engine |
| 14 | CONTENTION |
| 15 | FETCH_MODE (0 private, 1 RR4) |

Sticky ERR sources: FIFO overflow/underflow, illegal CMD, illegal opcode, contention, stack fault, BIST fail, TRACE overflow, stuff/CRC if `CTRL.LINE_ERR_EN`, short SPI frame does **not** set ERR.

### 12.8 CTRL

**CTRL[15:0], reset 0:**

| Bit | Name |
| ---: | --- |
| 0 | IRQ_EN |
| 1 | ERR_IRQ_EN |
| 2 | FIFO_IRQ_EN |
| 3 | CLR_ERR, write-1-clear, self-clears |
| 4 | CLR_IRQ, write-1-clear, self-clears |
| 5 | LINE_ERR_EN |
| 6 | TRACE_IRQ_EN |
| 7 | SNIFF_IRQ_EN |
| 9:8 | DEBUG_SEL: 0 PC, 1 TRACE nibble, 2 DPLL phase, 3 engine id + RUN |
| 10 | SNIFF_ALWAYS |
| 11 | LOOP_DRIVE |
| 12 | HALT_HOLD |
| 13 | SWAP_CLEAR_REGS |
| 15:14 | RSV, read 0 |

`IRQ_OUT` pad = IRQ sticky AND `CTRL.IRQ_EN`.

### 12.9 Load / reload sequence

After select, cold power-up, or Tiny Tapeout reselection:

1. Drive `CORE_RUN=0`. Pulse `rst_n`.
2. Wait `STATUS.BIST_DONE=1`. Abort if `BIST_FAIL`.
3. Dummy 32-bit frame of zeros. First MISO response is 0.
4. Optional STATUS / READ_REG.
5. For each used engine: `SET_ENGINE`, `SET_IMEM_PTR 0`, `BURST_WRITE_IMEM` 256 words. Unused slots = `NOP`.
6. `WRITE_NCO`, `WRITE_PINMAP`, `WRITE_LINECFG`, `WRITE_EXEC`, `SET_MODE`.
7. Optional `PUSH_TX`.
8. `WRITE_ENGINE_RUN`. Drive `CORE_RUN=1`.
9. Runtime: FIFO, STATUS, TRACE, SNIFF. Config writes require the target engine halted or `CORE_RUN=0`.
10. New protocol on one engine: halt that engine, burst its IMEM, run that engine. Other engines continue.
11. Bank swap: preload shadow, `SWAP_BANK`.

Deselect loses SRAM. Repeat the full sequence after reselection.

`SOFT_RESET` magic `0xA5A5` clears engine registers, FIFOs, IRQ/ERR, PINMAP, MODE, TRACE arm, pads. It does **not** clear IMEM. It does **not** clear `NCO_INC`. Wrong magic sets ERR.

---

## 13. Reset, BIST, deselect

**Hard reset (`rst_n=0` or `ena=0`):** listed flops reach the known state. SRAM contents are undefined after `rst_n` and lost after `ena=0`.

| State | Reset value |
| --- | --- |
| PC, SP, stacks | 0 |
| OSR, ISR, X, Y, T, NCO | 0 |
| CTRL, MODE, ENGINE_RUN | 0 |
| FIFOs | empty |
| IRQ, ERR | 0 |
| PINMAP.OD, uio_oe, uio_out | 0 |
| TRACE | disarmed, pointers 0, counter 0 |
| LINECFG, CRC | 0 |
| SPI shifter | idle, MISO 0 |
| BIST | starts after reset release while selected |

`ena=0` forces pads safe: `uio_oe=0`, `uo_out=0`.

All RTL flops use synchronous active-low reset on `posedge clk`, derived from `rst_n && ena`.

---

## 14. Program catalogue

Each program is a reloadable image for one or more engines. Protocol support is the image, not RTL. Combined roles are allowed. Every shipped image includes a `.timing.json` contract.

| Program | Role | Accelerators / features |
| --- | --- | --- |
| `uart_8n1.asm` | UART 8N1 TX+RX combined, 115200, 1 Mbaud, 3 Mbaud | NCO |
| `spi_master_mode0.asm` … `mode3.asm` | SPI master, full duplex | side-set SCLK |
| `spi_slave_mode0.asm` … `mode3.asm` | SPI target | WAIT on CS/SCLK |
| `i2c_ctrl.asm` | I2C controller 100/400 kHz, stretch, repeated START, NACK | OD clamp |
| `i2c_target.asm` | I2C target | OD, WAIT |
| `usb_ls_device_hid.asm` | Enumeration, EP0, interrupt IN | DPLL, NRZI, stuff, CRC5/16 |
| `usb_ls_host.asm` | Reset, SOF, device read | same |
| `rmii_10m_mac.asm` | Preamble, SFD, CRC32, IPG, cut-through | CRC32, NCO |
| `can_2_0.asm` | Bit stuff, CRC-15, ACK slot | STUFF+CRC, CAN transceiver Pmod |
| `jtag_tap.asm` | IDCODE, shift IR/DR | side-set |
| `swd.asm` | SWD read/write | side-set, turnaround |
| `ps2_host.asm` / `ps2_device.asm` | PS/2 | OD clock/data |
| `onewire.asm` | Reset pulse, slots | WAIT timeout |
| `sniff_decode.asm` | Passive observer | TRACE |
| `mitm_i2c.asm` / `mitm_spi.asm` / `mitm_uart.asm` | Splice + FAULT | TRACE |
| `ws2812.asm` | 800 kHz T0H/T1H | NCO |
| `blink_custom.asm` | Non-serial pin pattern | NCO |
| `custom_9n2_mark.asm` | Invented UART: 9 data bits, mark parity, 2 stops | NCO |

WS2812 and the invented UART are flexibility proofs: protocols the architecture was not “designed as”.

Rev 0.6 images that fit 32×16 do not run on this ISA. The assembler and programs are rewritten for 32-bit LUMEN-4 encodings.

---

## 15. Pmod and external parts

The die has digital 3.3 V I/O only. The Pmod, documented in the repo, carries:

- Pull-ups for I2C, PS/2, 1-Wire
- CAN transceiver
- Ethernet RMII PHY + magnetics
- USB LS: D+/D− direct 3.3 V, 1.5 kΩ device pull-up or 15 kΩ host pull-downs, selected by jumpers
- Optional TX–RX loopback jumpers
- Optional dedicated oscillator for 10BASE-T ppm claims
- Optional external MCU + EEPROM for the MITM demo

No analog pad is used. PHY and transceiver stay off-die.

---

## 16. Toolchain and timing contracts

| Tool | Role |
| --- | --- |
| Assembler | 32-bit, labels, `.engine`, `.nco hz=`, `.crc poly=`, `.side_set`, `.line`, `.stuff` |
| Disassembler | Hex → listing |
| Timing checker | WCET, baud error, OD, static PINMAP contention |
| Uploader | Burst load, partial engine reload, bank swap |
| Host decoders | UART, SPI, I2C, USB, CAN, JTAG |
| UI | §17 |
| Images | `programs/*.asm` + hex + `.timing.json` |

`.timing.json` fields, locked:

```
engine, nco_inc, f_clk_hz, fetch_mode,
blocks[]: {name, pc0, pc1, wcet_ticks, wcet_clk},
baud: {target_hz, actual_hz, error_ppm},
pins[]: {index, od, oe_reset, owner},
wait_worst_ticks,
side_set: bool
```

cocotb replays each shipped contract against RTL cycle counts.

---

## 17. Host experience

Host: RP2350 demo board plus laptop. The screen is the instrument.

**Boot.** Select design, `rst_n`. SRAM BIST bar. Then `IMEM undefined → load`. Burst four banks, milliseconds. Pads High-Z until the first `ENGINE_RUN`.

**Main view — four lanes.** Each lane: engine, live PC, owned pins, FIFO level, NCO Hz, last IRQ. TRACE waveforms on top, protocol decode below, aligned on the same `clk` timestamp.

**Scene 1 — reload.** UART echo. One button: bank B preloaded with SPI. Swap. Pins change personality without resetting the RP2350 USB-serial link. Counter: swap copy cycles plus 2-FF resync.

**Scene 2 — unknown.** `MODE=SNIFF`. Attach a module with undocumented baud. Histograms fill. Candidate: `UART 8N1 57600`. Accept → EMU + decode. First received character shown as ASCII.

**Scene 3 — USB.** The Tiny Tapeout chip is the USB LS device; a second PC USB port is the host. Enumeration, the chip types `LUMEN`. Then jumpers flip to host role, a USB LS mouse, motion decoded on screen. DPLL lock indicator.

**Scene 4 — four protocols.** UART shell + I2C EEPROM dump + SPI JEDEC ID + blink. Four decoders. Engine load displayed.

**Scene 5 — MITM.** I2C between an external MCU and an EEPROM, LUMEN in the middle. Trace A and trace B identical. Slider `flip bit`. Next transaction: red NACK, faulty bit highlighted, splice latency in cycles.

**Scene 6 — timing fault.** Force NCO 3 % wrong. UART RX framing errors. TRACE shows sampling drifting off bit centre. LOOP recalibration: ppm → 0.

**Scene 7 — never-planned protocol.** Load WS2812, or invent a protocol during the demo (mark parity, 9 data bits, 2 stops). It talks. Flexibility, visible.

A three-minute video of scenes 2, 3, and 5 is optional. Jane Street will watch a demo if provided.

---

## 18. Verification

Verification is a judging criterion. Each layer has an oracle.

### 18.1 Layers

1. **Golden model** — cycle-accurate four engines, LINE, TRACE, SPI burst, MODE, contention, NCO, DPLL.
2. **cocotb co-simulation** — pin-accurate every `clk`, RTL versus golden, as in rev 0.6, extended.
3. **Constrained-random** — legal ISA programs, random PINMAP, NCO, OD, concurrent host FIFO. Scoreboard = golden. Coverage: opcodes × engines × MODE × occupancy.
4. **Formal** Yosys / SymbiYosys.
5. **Independent protocol vectors** — USB CRC from the USB spec, Ethernet CRC-32, CAN CRC-15, UART ±2 %, SPI CPHA, I2C stretch.
6. **Mutation** — one wrong ISA bit turns at least one test red.
7. **Gate-level** after GDS: reset, BIST, burst load, UART, OD clamp.
8. **Timing contracts** — every shipped `.asm` has a `.timing.json` replayed in cocotb.

### 18.2 Formal properties (locked)

- `PINMAP.OD[i]=1` ⇒ pad `uio_out[i]=0`
- `MODE=SNIFF` ⇒ `uio_oe==0`
- contention ⇒ offending OE bits 0 on the next cycle
- FIFO never silently overwrites
- one pin, one driving owner
- `ena=0` ⇒ pads safe
- `SWAP_BANK` ⇒ no mixed A/B fetch
- WAIT with `TO_EN=1` eventually completes
- DPLL and NCO flops reset to 0
- SRAM BIST_FAIL blocks ENGINE_RUN

### 18.3 Protocol benches

- UART TX+RX combined at 115200, 1 Mbaud, 3 Mbaud; framing error; break; FIFO overflow.
- SPI master and slave, modes 0–3, full duplex, CS framing.
- I2C controller and target: START, repeated START, ACK/NACK, stretch, multi-byte, OD pads never drive 1.
- USB LS: chirp not required (LS only); reset SE0; enumeration subset; CRC fail path; DPLL lock.
- RMII: preamble/SFD, CRC32 good and bad, IPG, cut-through.
- CAN: stuff error, CRC-15, ACK.
- Reload one engine while another runs UART.
- SNIFF histogram of a known UART baud.
- MITM nominal identity and one FAULT flip.
- Power-down (`ena=0`) then full reload.
- `PROG_CLK` at `clk/4` and faster-than-limit fail-closed.
- Reset during WAIT, blocking PULL, burst, and DPLL lock.

### 18.4 Write-up rule

The verification write-up states what AI tools generated and what was proved. Jane Street asks for that distinction. A checkbox stays checked only when a test or formal job asserts it.

### 18.5 Coverage still required before claiming done

GDS, precheck, gate-level, mapped IHP area, and 60 MHz timing close are open until the flow produces them. Generic Yosys cell counts are not IHP area.

---

## 19. Sign-off, electrical safety, refusals

### 19.1 Microarchitecture rules

- Prefetch only if occupancy remains published and deterministic.
- No inferred latches. Combinational blocks assign defaults.
- SRAM: 1-cycle access, SDC on macro pins, hold on DOUT.
- Primary fetch: 1 instruction per engine tick.
- Fallback fetch: occupancy table ×4 when four engines run.
- No CPU. No interrupts into a core that does not exist. WAIT FLAG is the synchronisation primitive.
- Ethernet store-and-forward of a full frame is forbidden.
- USB LS: FIFO 16 words, DPLL lock < 8 sync bits.

### 19.2 Timing / sign-off

- Close 60 MHz after P&R with custom SDC for macros.
- Conservative `set_input_delay` / `set_output_delay` against the 10 ns pad estimate.
- Registered outputs, hold clean.
- CTS, density, `ExtendPowerStripes`, LVS, IR-drop.
- If GitHub Actions hits the 6-hour limit: harden locally and submit with the custom GDS action.
- GLS: reset, OD, UART.

### 19.3 Electrical safety

- Reset: High-Z, OD off.
- Engine halt: owned pins High-Z by default.
- I2C image without OD: timing checker refuses the image. Hardware can force OD through PINMAP.
- Contention fails closed.
- USB: D+ and D− are never driven as conflicting SE0 except by the explicit SE0 encoder path.
- Open-drain pads never drive 1.

### 19.4 Explicit refusals

- Hardcoded UART / SPI / I2C / USB / Ethernet FSMs.
- A general RISC-V that consumes area and misses 1-cycle pin toggle.
- 32-word IMEM “because demos fit”.
- `BANK_SEL` consumed and unused.
- `DEBUG = PC[3:0]` as the only observability.
- Protocols demonstrated without reload, without a target role where claimed, and without measured timing.
- Analog pads.
- A second RTL clock.
- Silent SRAM or ISA changes after this SPEC is the lock.

### 19.5 Implementation order after this revision

This SPEC is the lock. RTL, tests, `info.yaml`, assembler, and docs follow it. The following must land before rev 1.0 is claimed implemented:

1. SRAM on: 4×256×32 IMEM (or documented 2P fallback), FIFO ≥16, TRACE 1024×16.
2. 32-bit ISA, 4 engines, NCO, side-set, WAIT timeout.
3. Pinout: `BANK_SEL` → `PROTO_IN_2/3`. Top module `tt_um_Henix212_lumen` is already the repo name.
4. MODE SNIFF / MITM / LOOP.
5. Clock 60 MHz.
6. Host burst + bank swap.
7. Program catalogue §14.
8. Verification plan §18.

Contest constants stay: 8x4, template main CMOS5L, `tt_um_*`, `rst_n`, one `clk`, public repo, GDS, precheck.

---

## 20. Document history

| Rev | Change |
| --- | --- |
| 0.1 | Initial architecture sketch |
| 0.2 | Bit-level lock: 32×16 IMEM, 4×16 FIFOs, ISA maps, 24-bit SPI + IMEM_PTR |
| 0.3 | ASCII diagrams; lock NOP/BUSY/OSR_EMPTY/ISR_FULL; SPI response fields |
| 0.4 | DJNZ, WAIT on clk, PINMODE, pin reset, SPI CDC, load sequence, ≤32-word demos |
| 0.5 | Occupancy, half-bit UART ticks, input sync, OE vs data, COUNT saturate, dummy SPI frame, short-CS abort |
| 0.6 | Documentation pass. POP_RX error payload aligned to STATUS. Shipped images listed. |
| **1.0** | **LUMEN-4 ceiling.** SRAM enabled. Four engines. 32-bit ISA. LINE datapath. TRACE/SNIFF/MITM/LOOP. 60 MHz. Burst host SPI. USB LS, RMII 10 Mbit, CAN, JTAG/SWD, PS/2. Timing contracts. Rev 0.6 ISA and FF-only storage retired. |

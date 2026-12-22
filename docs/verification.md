# Master Test Specification — Reprogrammable Protocol Emulator

This document is the coverage contract for verification. Implementation tests live under `test/`. The oracle is `sim/golden_model.py`. Local requirements come from `SPEC.md` and `RULES.md`. External protocols are demonstrated by **reloaded microcode**, not hardcoded FSMs.

**How to use:** mark `- [x]` only when a cocotb (or formal) test asserts the item against RTL and, where noted, against the golden model.

**Legend**

| Tag | Meaning |
| --- | --- |
| SPEC | Project `SPEC.md` |
| TT | Tiny Tapeout / Jane Street contest rules |
| UART | De-facto async serial 8N1 (TTL), not RS-232 voltages |
| SPI | De-facto Motorola/NXP SPI, 4 modes |
| I2C | NXP UM10204 |

---

## 0. Cross-cutting platform constraints

### Standard compliance

- [ ] Design uses Tiny Tapeout pins only: `ui_in[7:0]`, `uo_out[7:0]`, `uio_*[7:0]`, `clk`, `rst_n`, `ena`.  
  Sources: [TT rules](RULES.md) §3; [SPEC.md](SPEC.md) §2
- [ ] All outputs are driven; unused inputs are consumed.  
  Sources: TT Verilog template; `.cursorrules`
- [ ] No reliance on flop power-on-zero; `rst_n` produces the known state in SPEC §5.7.  
  Sources: RULES.md §3; SPEC.md §5.7
- [ ] After deselect / power-down, IMEM and all state are gone; host reloads with SPEC §3.5.  
  Sources: RULES.md §3; SPEC.md §3.5, §5.7
- [ ] 3.3 V digital I/O; I2C pull-ups are external (Pmod), not on-chip analog pads.  
  Sources: RULES.md §3; [UM10204](https://www.nxp.com/docs/en/user-guide/UM10204.pdf) §3.1.1 (open-drain + pull-up)

### Edge cases & failure modes

- [ ] `ena` held 1 while selected; design still resets from `rst_n`.
- [ ] Reset during SPI frame, `WAIT`, `IN`/`OUT`, blocking `PULL`.
- [ ] `CORE_RUN` change is observed only after 2-FF sync.  
  Sources: SPEC.md §3.1

### Sources & references

- Jane Street / Tiny Tapeout contest: `RULES.md`
- Tiny Tapeout IHP template pinout: `info.yaml`
- Project lock: `SPEC.md` rev 0.5

---

## 1. Pads, reset, `PINMODE`, open-drain

### Standard compliance

- [ ] Hard reset: `uio_oe=0`, `uio_out=0`, `PINMODE=0`, `BUSY=0`, `ERR=0`, IRQ sticky=0, FIFOs empty, `PC=0`.  
  Sources: SPEC.md §5.7
- [ ] Push-pull (`PINMODE[i]=0`): OE=1 drives `uio_out` 0 or 1; OE=0 = High-Z.  
  Sources: SPEC.md §2 PINMODE
- [ ] Open-drain (`PINMODE[i]=1`): pad `uio_out[i]` is forced 0; OE=1 pulls low; OE=0 releases.  
  Sources: SPEC.md §2; UM10204 §3.1.1
- [ ] Pad equations: `uio_out_pad[i] = PINMODE[i] ? 0 : shadow[i]`.  
  Sources: SPEC.md §2
- [ ] OE independent of data: after reset, `OUT`/`SET` of data does not appear until OE is set.  
  Sources: SPEC.md §2, §4.6
- [ ] `SOFT_RESET` magic `0xA5A5` clears pads/`PINMODE`/PC/FIFOs; preserves IMEM and `CLK_DIV`.  
  Sources: SPEC.md §5.7
- [ ] Wrong `SOFT_RESET` magic sets `ERR` and does not clear.  
  Sources: SPEC.md §5.4, §5.7

### Edge cases & failure modes

- [ ] Microcode writes `uio_out` shadow = 1 on an OD pin → pad stays 0.
- [ ] `SET DEST=001/011` forces corresponding `uio_out` shadow bits to 0.
- [ ] I2C program without `WRITE_PINMODE` is treated as a host error in tests (fail closed if pad drives 1).
- [ ] Halt (`CORE_RUN=0`) stops PC; pin shadows hold until reset/`SOFT_RESET` (SPEC does not auto Hi-Z on halt).  
  Sources: SPEC.md §3.4–§3.5 (halt); §5.7 (reset Hi-Z)
- [ ] `SOFT_RESET` while `CORE_RUN=1`: pads Hi-Z, execution resumes at `PC=0` with preserved IMEM.  
  Sources: SPEC.md §3.5

### Sources & references

- SPEC.md §2, §4.6, §4.9, §5.7
- NXP UM10204 I2C-bus specification: https://www.nxp.com/docs/en/user-guide/UM10204.pdf
- RULES.md: flops need `rst_n`; Pmod pull-ups

---

## 2. Host programming SPI (slave, 24-bit frames)

This is the chip control protocol, distinct from bit-bang SPI on `uio`.

### Standard compliance

- [ ] Slave, SPI Mode 0: CPOL=0, CPHA=0; MOSI sampled on rising `PROG_CLK`; MISO changes on falling edge (host view).  
  Sources: SPEC.md §5.1; Motorola/NXP SPI Mode 0 (CPOL/CPHA), e.g. NXP SPI Block Guide / common Mode 0 definition: clock idle low, sample on leading rising edge
- [ ] MSB first.  
  Sources: SPEC.md §5.1
- [ ] Frame is exactly 24 bits: `[23:20] CMD | [19:16] ADDR | [15:0] DATA`.  
  Sources: SPEC.md §5.2
- [ ] RTL clocks only from `clk`; `PROG_*` synchronized with 2 FF; no `posedge PROG_CLK` domain.  
  Sources: SPEC.md §3.1, §5.1
- [ ] Host `f_PROG_CLK <= f_clk/4`.  
  Sources: SPEC.md §3.1
- [ ] Response lag: frame *N* MISO is the result of frame *N−1*; after reset, first response is 0.  
  Sources: SPEC.md §5.5, §3.5
- [ ] Success: `RESP_CODE=CMD`, `RESP_ADDR=ADDR`. Error: `RESP_CODE=0xF`, `RESP_DATA={8'b0,STATUS}`.  
  Sources: SPEC.md §5.5
- [ ] Dummy first frame is all zeros (`CMD=STATUS`).  
  Sources: SPEC.md §3.5
- [ ] IMEM addressed only by 5-bit `IMEM_PTR`; 4-bit SPI `ADDR` ignored on IMEM CMDs.  
  Sources: SPEC.md §5.3
- [ ] All CMDs `0x0`–`0xC` and reserved `0xD`–`0xF` behave as SPEC §5.4.
- [ ] `READ_REG` map `0x0`–`0x9`; other `ADDR` → 0 + `ERR`.  
  Sources: SPEC.md §5.4
- [ ] Config writes (`IMEM`, `CLK_DIV`, `X`, `Y`, `IMEM_PTR`, `PINMODE`) require `CORE_RUN=0`; else `ERR` and no side effect.  
  Sources: SPEC.md §5.1, §5.4
- [ ] `PUSH_TX` / `POP_RX` / `STATUS` / `READ_*` / `WRITE_CTRL` allowed while running.  
  Sources: SPEC.md §5.4

### Edge cases & failure modes

- [ ] `CS_N` rises before 24 bits → frame discarded, no commit.  
  Sources: SPEC.md §5.1
- [ ] `CS_N=1` while `PROG_CLK` toggles → no shift.
- [ ] `PROG_CLK` at exactly `clk/4` still transfers; faster than `clk/4` must not silently commit a partial/wrong command (fail or drop).  
  Sources: SPEC.md §3.1
- [ ] `IMEM_PTR` wraps 31→0 on the 33rd auto-inc access.
- [ ] 32× `WRITE_IMEM` after `SET_IMEM_PTR 0` fills every slot; unused slots = NOP `16'hE000`.  
  Sources: SPEC.md §3.5, §4.1
- [ ] `READ_IMEM` allowed while running; returns the word then increments ptr (lagged).
- [ ] `PUSH_TX` when TX full → `ERR`, FIFO unchanged.
- [ ] `POP_RX` when RX empty → `ERR`, `RESP_DATA=0`.
- [ ] `STATUS` bits match FIFO flags, `BUSY`, IRQ sticky, `ERR`, synchronized `CORE_RUN`.  
  Sources: SPEC.md §5.6
- [ ] `CTRL.CLR_ERR` / `CLR_IRQ` write-1-clear and self-clear in `CTRL`.
- [ ] `IRQ_OUT` pad = sticky AND `IRQ_EN`; `STATUS.IRQ` is pre-gate sticky.  
  Sources: SPEC.md §5.6, Q2
- [ ] Load sequence §3.5 end-to-end, including dummy frame and lagged readback of all 32 IMEM words.

### Sources & references

- SPEC.md §3.1, §3.5, §5
- SPI Mode 0 timing: Motorola SPI / NXP SPI block guide (CPOL=0, CPHA=0)
- Contest reload after power-down: RULES.md §3

---

## 3. Sequencer ISA (internal execution “protocol”)

### Standard compliance

- [ ] Instruction format `[15:13] OPCODE | [12:8] DELAY | [7:0] OPERANDS`.  
  Sources: SPEC.md §4.1
- [ ] Eight opcodes `JMP WAIT IN OUT PUSH PULL SET IRQ` as SPEC §4.2.
- [ ] NOP encoding `16'hE000`; `DELAY n` uses the same IRQ NOP with `DELAY=n`.  
  Sources: SPEC.md §4.1
- [ ] Occupancy: SET/JMP/IRQ/PUSH/PULL/NOP = 1 action tick + DELAY; IN/OUT = COUNT ticks + DELAY; WAIT stalls on `clk` then DELAY; blocking PULL DELAY starts after pop.  
  Sources: SPEC.md §3.4
- [ ] Tick period = `(CLK_DIV+1)` system clocks; reset `CLK_DIV=0`.  
  Sources: SPEC.md §3.1
- [ ] `PC` 5-bit, wrap 31→0; jumps absolute 0..31.  
  Sources: SPEC.md §3.4, §4.3
- [ ] `CORE_RUN=0` freezes fetch/execute.  
  Sources: SPEC.md §3.4
- [ ] `BUSY=1` whenever synchronized `CORE_RUN=1` and not in reset, including `WAIT` and blocking `PULL`.  
  Sources: SPEC.md §2, §5.6
- [ ] `DEBUG_STATE = PC[3:0]`.  
  Sources: SPEC.md §2
- [ ] Input pins used by WAIT/IN/JMP_PIN are the synchronized samples.  
  Sources: SPEC.md §3.1, §4.4, §4.5

### JMP / DJNZ

- [ ] All 8 conditions: ALWAYS, X_ZERO, Y_ZERO, DJNZ_X, PIN_HIGH, PIN_LOW, OSR_EMPTY, DJNZ_Y.  
  Sources: SPEC.md §4.3
- [ ] Taken → `PC<=ADDR`; not taken → `PC+1` with wrap.
- [ ] DJNZ: test `!=0`, then decrement, then jump; not-taken leaves 0 and does not decrement.
- [ ] Bottom-tested loop `SET X, N-1` + body + `DJNZ_X` runs body N times for N=1..32.
- [ ] `X_ZERO` / `Y_ZERO` do not decrement.
- [ ] `JMP_PIN` reset 0; `SET DEST=110` updates it; PIN_HIGH/LOW use WAIT pin map.
- [ ] DELAY applies after branch decision.

### WAIT

- [ ] POL 0 waits for low; POL 1 waits for high.
- [ ] PIN_SEL 0–7 = `uio_in`; 8–9 = PROTO_IN; A–F read as 0.
- [ ] Sample every `clk`, not only on divided ticks.
- [ ] Already-true pin completes without extra stall beyond occupancy.
- [ ] Never-matching pin stalls forever; `BUSY` stays 1; test uses timeout.
- [ ] RSV bits ignored by HW.

### IN / OUT / shifters

- [ ] COUNT 1..16 as written; COUNT 0 → 16; COUNT 17..31 → 16.  
  Sources: SPEC.md §4.5, §4.6
- [ ] IN: each tick sample then `ISR <= {ISR[14:0], sample}` (MSB-first fill).
- [ ] OUT: each tick drive `OSR[15]`, then `OSR <= {OSR[14:0], 0}`.
- [ ] All IN SRC encodings, including reserved SRC → sample 0.
- [ ] All OUT DST encodings; DST 111 aliases 000.
- [ ] OUT data DST does not change OE.
- [ ] OUT OE DST: bit 1 → OE=1; bit 0 → OE=0; corresponding out shadow forced 0.
- [ ] After last OUT bit: `OSR_EMPTY=1`. Successful PULL clears it.
- [ ] `ISR_COUNT` / `ISR_FULL` set at 16 accumulated IN bits; PUSH+CLR clears; IRQ clear-RX clears.

### PUSH / PULL

- [ ] PUSH writes ISR to RX FIFO; full → ERR, no overwrite, PC still advances after DELAY.
- [ ] PUSH IF=1 and ISR_FULL=0 → skip, no ERR.
- [ ] PUSH CLR=1 clears ISR / ISR_FULL / ISR_COUNT after success only.
- [ ] PULL success loads OSR from TX.
- [ ] PULL BLK=0 empty → OSR=0, ERR, OSR_EMPTY=1.
- [ ] PULL BLK=1 empty → stall until host PUSH_TX; then DELAY.

### SET / IRQ

- [ ] All 8 SET DEST encodings, including split `uio[4:0]` vs `uio[7:5]`.
- [ ] SET X/Y zero-extend 5-bit immediate; WRITE_X/Y while halted load 16-bit.
- [ ] IRQ IDX 0–4 actions; 5–7 reserved NOP.
- [ ] SET+CLR → CLR wins; SET=CLR=0 → NOP.
- [ ] IRQ clear TX/RX resets pointers and empty/full.

### Edge cases & failure modes

- [ ] Execute after reset without rewriting IMEM is undefined; tests always reload 32 slots.
- [ ] Program of 32 NOPs wraps PC forever without hang of SPI STATUS.
- [ ] `CLK_DIV=0xFFFF` still ticks (period 65536 clocks); tests may use small dividers only, plus one large-div smoke if runtime allows.
- [ ] Concurrent host STATUS read while core runs does not disturb PC.
- [ ] Golden model matches RTL cycle occupancy for DELAY 0 and 31.

### Sources & references

- SPEC.md §3.3–§3.4, §4
- Occupancy / DJNZ / COUNT locks: SPEC.md rev 0.5

---

## 4. TX / RX FIFOs

### Standard compliance

- [ ] Depth 4, width 16, independent TX and RX.  
  Sources: SPEC.md §3.2
- [ ] Reset/SOFT_RESET: empty=1, full=0, ptrs=0.  
  Sources: SPEC.md §5.7
- [ ] Host PUSH_TX / POP_RX and core PULL / PUSH share the same FIFOs.  
  Sources: SPEC.md §3.2, §5.4

### Edge cases & failure modes

- [ ] Fill 4 → full; 5th push → ERR, no overwrite.  
  Sources: SPEC.md §4.7, §5.4
- [ ] Drain last word → empty; extra pop → ERR.
- [ ] Pointer wrap over ≥ 8 transactions with no lost/duplicated word.
- [ ] Order is FIFO (first in, first out), not LIFO.
- [ ] Core blocked on PULL; host PUSH_TX unblocks with that exact word.
- [ ] Core PUSH and host POP_RX concurrent: no lost word, no duplicate.
- [ ] Host PUSH_TX and core PULL in the same window: word is consumed once.
- [ ] `FIFO_IRQ_EN` raises IRQ sticky when RX not empty.  
  Sources: SPEC.md §5.6
- [ ] IRQ IDX clear TX/RX empties that FIFO only.

### Sources & references

- SPEC.md §3.2, §4.7–§4.8, §5.4, §5.6
- Formal: SPEC.md §7 item 3 (no silent overwrite without ERR)

---

## 5. UART (8N1) — reloaded microcode `uart_8n1`

UART here is TTL async serial on `uio`, not RS-232 voltages. Standard 8N1: idle high, start=0, 8 data bits **LSB first**, stop=1, no parity.

**ISA note:** hardware IN/OUT shift MSB-first (SPEC §4.5–§4.6). The UART program must present bits on the wire in **UART LSB-first** order. Tests check the wire, not the internal shift direction.

### Standard compliance

- [ ] Idle TX high after OE enable.  
  Sources: de-facto UART 8N1; SPEC.md §6.1
- [ ] Frame: start bit 0, 8 data bits LSB first, stop bit 1.  
  Sources: de-facto async serial; 16550-class UART framing (start/data/stop)
- [ ] TX of `0x00`, `0xFF`, `0x55`, `0xA5` at 115200 and 1 Mbaud (within tick programming).  
  Sources: SPEC.md §7
- [ ] RX recovers the same bytes via `PUSH` / `POP_RX`.
- [ ] Combined TX+RX image uses tick = half bit period and mid-bit sampling.  
  Sources: SPEC.md §3.1, §6.1, Q6
- [ ] TX-only or RX-only reload may use tick = 1 bit and `IN/OUT COUNT=8`.  
  Sources: SPEC.md §6.1
- [ ] Bit cell width matches programmed baud within a documented tolerance (e.g. ±2% of bit time at the chosen `CLK_DIV`).

### Edge cases & failure modes

- [ ] Back-to-back TX bytes; RX FIFO depth 4; 5th unread RX sets ERR on PUSH full.
- [ ] `0x00` (data all low) still has a valid start (already low) — start detect uses falling edge / WAIT low from idle high.
- [ ] Missing/low stop bit → framing error path (`ERR`/`IRQ` per program).  
  Sources: SPEC.md §6.1; .cursorrules edge coverage
- [ ] Start pulse shorter than 2-FF synchronizer may be missed; must not lock the core without test timeout.
- [ ] RX line held low (break) → repeated start/framing; recovery after line returns high.
- [ ] Reset mid-frame; after reload, next frame is clean.
- [ ] TX without OE enable: pad stays High-Z; test fails if program forgets OE.
- [ ] Baud mismatch TX vs checker → bit errors (negative test of the bench, not DUT).

### Sources & references

- SPEC.md §6.1, §7
- De-facto UART 8N1 framing (LSB first, idle high). RS-232 / TIA-232 is electrical only; this chip is 3.3 V TTL (RULES.md §3)
- No IETF RFC defines TTL UART; tests follow 8N1 industry convention

---

## 6. SPI master on `uio` — four reloaded modes

Chip is master. Pins (SPEC §2 / §6.2): MOSI, MISO or `PROTO_IN`, SCLK, CS_N. Push-pull. Modes 1/2/3 are other IMEM images, not hardcoded FSMs.

Mode table (Motorola):

| Mode | CPOL | CPHA | SCLK idle | Sample edge |
| --- | --- | --- | --- | --- |
| 0 | 0 | 0 | low | rising (leading) |
| 1 | 0 | 1 | low | falling (trailing) |
| 2 | 1 | 0 | high | falling (leading) |
| 3 | 1 | 1 | high | rising (trailing) |

SPI data is MSB first unless a program documents otherwise. Default tests use MSB first.

### Standard compliance

- [ ] Mode 0 image: idle CS high, SCLK low; 8-bit `0x00/0xFF/0xA5` loopback.  
  Sources: SPEC.md §6.2, §7
- [ ] Mode 1, 2, 3 images each reloaded and passing the same payload set.  
  Sources: SPEC.md §6.2, §7; .cursorrules “all 4 SPI modes”
- [ ] CS asserted for the whole 8-bit frame; deasserted after.
- [ ] Sample edge matches CPHA for that mode; sampling the opposite edge fails the checker.
- [ ] MOSI changes on the opposite edge from the sample (Mode 0: MOSI on falling, sample MISO on rising).
- [ ] Full-duplex: TX byte from `PULL` / host `PUSH_TX`; RX byte `PUSH` / `POP_RX`.

### Edge cases & failure modes

- [ ] External MISO stuck 0 → RX `0x00`; stuck 1 → RX `0xFF`.
- [ ] CS glitch / early CS rise aborts; next frame starts clean after program recovery.
- [ ] `CORE_RUN=0` mid-frame: PC stops; shadows hold; no further SCLK edges.
- [ ] Wrong mode image vs slave model (e.g. Mode 0 firmware vs Mode 1 slave) produces bit errors — proves the checker is mode-aware.
- [ ] SCLK frequency matches tick/`DELAY` programming.
- [ ] Reload from UART image to SPI image leaves no UART drive on SCLK/CS pins.

### Sources & references

- SPEC.md §2 pin table, §6.2, §7
- Motorola / NXP SPI: CPOL, CPHA, four modes; MSB-first typical  
  Reference overview: https://www.nxp.com (SPI Block Guide) and common Motorola SPI mode definition
- No IEEE standard for SPI; tests follow the 4-mode de-facto spec

---

## 7. I2C master open-drain — reloaded microcode `i2c_master_od`

### Standard compliance

- [ ] SDA/SCL `PINMODE=1`; pad `uio_out` never 1 on those pins.  
  Sources: SPEC.md §2, §6.3, §7; UM10204 §3.1.1
- [ ] Bus idle: SDA and SCL released (OE=0), pulled high externally in the bench.  
  Sources: UM10204 §3.1.1, §3.1.10
- [ ] START: SDA high→low while SCL high.  
  Sources: UM10204 §3.1.4
- [ ] STOP: SDA low→high while SCL high.  
  Sources: UM10204 §3.1.4
- [ ] Data bits change while SCL low; sampled while SCL high.  
  Sources: UM10204 §3.1.3–§3.1.5
- [ ] 7-bit address, MSB first, then R/W bit.  
  Sources: UM10204 §3.1.10–§3.1.11
- [ ] ACK: slave pulls SDA low during the 9th clock; NACK: SDA remains high.  
  Sources: UM10204 §3.1.6
- [ ] Write transaction: START, addr+W, ACK, data, ACK, STOP.
- [ ] Read transaction: START, addr+R, ACK, data, master ACK/NACK, STOP.
- [ ] Clock stretch: slave holds SCL low; master `WAIT`s for SCL high before continuing.  
  Sources: UM10204 §3.1.9; SPEC.md §6.3, §7

### Edge cases & failure modes

- [ ] Slave NACK on address → program raises `ERR`/`IRQ`; bus released or STOP per program.
- [ ] Slave NACK on data byte.
- [ ] Stretch longer than several bit times; no false timeout inside the DUT (`WAIT` is unbounded).
- [ ] Repeated START without STOP.  
  Sources: UM10204 §3.1.10
- [ ] Master NACK on last read byte (required so slave releases SDA).  
  Sources: UM10204 §3.1.6
- [ ] SDA change while SCL high that is not START/STOP is not generated by a correct master.
- [ ] Attempt to drive SDA/SCL push-pull high is clamped by PINMODE.
- [ ] Reset releases both lines (OE=0).
- [ ] Multi-byte write/read within FIFO depth 4.

### Sources & references

- NXP UM10204 I2C-bus specification and user manual: https://www.nxp.com/docs/en/user-guide/UM10204.pdf  
  - §3.1.1 open drain  
  - §3.1.4 START/STOP  
  - §3.1.6 ACK  
  - §3.1.9 clock stretching  
  - §3.1.10 7-bit addressing
- SPEC.md §2, §6.3, §7
- RULES.md: pull-ups on Pmod

---

## 8. Reprogramming / flexibility (contest criterion)

### Standard compliance

- [ ] Protocol behavior comes from IMEM, not a fixed UART/SPI/I2C FSM.  
  Sources: RULES.md §5; SPEC.md §1, §6
- [ ] Halt, load a different image, run: new pin protocol appears; old protocol stops.  
  Sources: SPEC.md §3.5 step 10
- [ ] `blink_custom` (or equivalent) runs a non-UART/SPI/I2C pin pattern from microcode.  
  Sources: RULES.md §5 flexibility
- [ ] Each demo image is ≤ 32 instructions.  
  Sources: SPEC.md §6

### Edge cases & failure modes

- [ ] Reload without rewriting all 32 slots leaves stale opcodes; tests always write 32 words.
- [ ] Simulated power-down: wipe TB state, reset, full §3.5 reload, protocol works again.
- [ ] `BANK_SEL` consumed but unused; toggling it does not change ISA behavior unless a later SPEC says so.

### Sources & references

- RULES.md §5
- SPEC.md §1, §3.5, §6

---

## 9. Formal checks

- [ ] `PINMODE[i]=1` ⇒ pad `uio_out[i]=0` always (including reset, SET poke, OUT).  
  Sources: SPEC.md §7; `test/formal/pinmode_od.sby`
- [ ] FIFO push-on-full / pop-on-empty never succeeds silently; `ERR` sticks until cleared.  
  Sources: SPEC.md §7; `test/formal/fifo_err.sby`

### Sources & references

- SPEC.md §7
- SymbiYosys / Yosys formal flow

---

## 10. Gate-level

- [ ] After GDS, GL sim repeats reset + SPI load + one UART or blink smoke test.  
  Sources: RULES.md §4 (GL strongly recommended); `test/README.md` `make GATES=yes`

---

## 11. Coverage map (file → sections)

| Test file | Sections |
| --- | --- |
| `test/test_reset.py` | §0, §1 |
| `test/test_prog_spi.py` | §2 |
| `test/test_isa.py` | §3 |
| `test/test_fifo.py` | §4 |
| `test/test_uart.py` | §5 |
| `test/test_spi.py` | §6 |
| `test/test_i2c.py` | §7 |
| `test/test_reload.py` | §0 deselect, §8 |
| `test/formal/*.sby` | §9 |

---

## Document history

| Rev | Change |
| --- | --- |
| 0.1 | Initial master test specification from SPEC.md 0.5 and protocol standards |
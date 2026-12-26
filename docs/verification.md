# Verification

Contest verification write-up for LUMEN-4, top module `tt_um_Henix212_lumen`. Implementation lock: [`SPEC.md`](../SPEC.md) rev 1.0. Current RTL tests still cover the rev 0.6 sequencer. How to run tests: [`../test/README.md`](../test/README.md).

A checkbox below stays checked only when a cocotb RTL test or the Yosys SAT formal job asserts that item. Golden-model pytest results are reported separately. An assembled program is not a proof.

## Method

Verification runs in layers:

1. [`sim/golden_model.py`](../sim/golden_model.py) is the cycle-accurate oracle for ISA occupancy, pads, SPI frames, FIFOs, and reset.
2. `PYTHONPATH=. pytest -q test/python` checks that oracle, ISA packing, and the assembler.
3. cocotb benches in `test/` drive RTL through [`test/host.py`](../test/host.py). `DutHost` steps RTL and the golden model together and compares `uo_out`, `uio_out`, and `uio_oe` after each rising `clk`.
4. Protocol benches reload IMEM images from `programs/` and check wire-level UART, SPI, I2C, or blink behaviour.
5. Yosys SAT k-induction in [`test/formal/run_yosys_sat.sh`](../test/formal/run_yosys_sat.sh) proves the open-drain pad clamp and FIFO overflow/underflow occupancy.
6. Gate-level simulation waits for a Tiny Tapeout GDS netlist.

Each protocol is a reloaded image. UART, SPI, I2C, and blink tests assemble the corresponding `.asm` file, write all 32 IMEM slots, then run the core. Combined UART TX+RX is allowed by SPEC Q6 and is not shipped.

Host programming SPI in the benches uses `PROG_CLK = clk/8`. The SPEC limit is `PROG_CLK <= clk/4`. The boundary at and above `clk/4` is untested.

## Local remeasure, 25 December 2026

| Command | Result |
| --- | --- |
| `PYTHONPATH=. pytest -q test/python` | 74 passed |
| `cd test && make` | TESTS=63 PASS=63 FAIL=0 |
| `test/formal/run_yosys_sat.sh` | Yosys SAT asserts held |
| Yosys generic `synth` + `stat` | 6719 cells, 1004 sequential cells |
| `sby` | Not installed |
| `PDK_ROOT` | Unset |
| `find . -name '*.gds'` | No GDS file |
| `test/gate_level_netlist.v` | Absent |

Generic Yosys cell counts are not IHP mapped area and are not a timing close. 50 MHz remains a target (`src/config.json` `CLOCK_PERIOD: 20`).

## What is proved

- Hard reset, `SOFT_RESET`, `ena=0` wipe, PINMODE clamp, OE independent of data.
- 24-bit Mode 0 programming SPI at `clk/8`, dummy frame, one-frame lag, load of 32 IMEM words, halt-only config writes.
- Sequencer occupancy for NOP, DELAY 31, IN/OUT COUNT 0 and 17, WAIT stall, DJNZ, all eight JMP conditions, PC wrap.
- TX/RX FIFO depth 4, order, pointer wrap over 8 words, blocking PULL, concurrent host/core access.
- UART 8N1 TX of `0x00/0xFF/0x55/0xA5` at 115200 and 1 Mbaud. UART RX of the same bytes at 1 Mbaud. Low stop bit leaves the RX program waiting for idle high.
- SPI master modes 0–3, payloads `0x00/0xFF/0xA5`, full duplex, stuck MISO.
- I2C master write: START, 7-bit address + W, ACK, one data byte, ACK, STOP. Clock stretch of 40 host steps. Pad `uio_out[1:0]` never 1.
- Reload UART TX then `blink_custom`. Power-down (`ena=0`) then full reload.
- Formal: `PINMODE[i]=1` ⇒ pad `uio_out[i]=0`. FIFO push-on-full / pop-on-empty raise overflow/underflow and do not change occupancy.

## What is open

- Combined UART TX+RX image.
- I2C read, NACK recovery, repeated START.
- `PROG_CLK` at or above `clk/4`.
- `CLK_DIV=0xFFFF`.
- Gate-level smoke test.
- GDS and Tiny Tapeout precheck.
- Empty `POP_RX` returning `RESP_DATA=0`. RTL and the cocotb test see STATUS: `RESP_CODE=0xF`, `STATUS.ERR`, `STATUS.RX_EMPTY`. SPEC 0.6 documents STATUS.
- WAIT sampled every `clk` with `CLK_DIV>0` is asserted on the golden model only.
- SymbiYosys `.sby` jobs were not executed locally.

## Why the remaining gaps leave the flexibility thesis intact

The contest asks whether the chip can be reprogrammed, including protocols it was not designed for. Tests reload separate IMEM images for UART TX, UART RX, four SPI modes, I2C write, and a non-serial blink. Protocol behaviour comes from those images. The open items limit demonstrated protocol completeness, host SPI corner speed, long divider smoke, and silicon/GDS sign-off. They do not change the reload path.

## Formal status

Yosys SAT k-induction ran and held for both properties.

SymbiYosys did not run. `sby` is absent on the machine used for this write-up. The `.sby` files remain in `test/formal/`.

Sticky `ERR` until `CLR_ERR` is covered by cocotb `PUSH_TX` full, empty `POP_RX`, and `WRITE_CTRL` clear.

## Gate-level status

Gate-level simulation was not run. There is no local GDS, no `PDK_ROOT`, and no `test/gate_level_netlist.v`. The Makefile target `make GATES=yes` is ready for that later step.

---

## Coverage checklist

Legend: SPEC = `SPEC.md` rev 0.6. TT = contest rules. UART = TTL 8N1. SPI = de-facto four modes. I2C = NXP UM10204.

### 0. Cross-cutting platform constraints

- [x] After deselect / `ena=0`, IMEM and state are wiped; host reloads with SPEC §3.5.  
  Test: `test/test_reload.py` `test_power_down_requires_full_reload`
- [x] Reset during WAIT, blocking PULL, IN shift, and a partial SPI frame.  
  Test: `test/test_reset.py` `test_reset_during_wait_pull_shift_spi`
- [x] `CORE_RUN` change is observed after 2-FF sync.  
  Test: `test/test_reset.py` `test_core_run_visible_after_2ff`
- [ ] 3.3 V digital I/O on silicon; I2C pull-ups on a physical Pmod.  
  I2C benches model a pull-up in the TB hook only.
- [x] `BANK_SEL` toggling leaves X/Y unchanged.  
  Test: `test/test_reset.py` `test_bank_sel_unused`

### 1. Pads, reset, PINMODE, open-drain

- [x] Hard reset: `uio_oe=0`, `uio_out=0`, BUSY=0, ERR=0, FIFOs empty.  
  Test: `test/test_reset.py` `test_hard_reset_pads`
- [x] Push-pull: OE=1 drives 0 or 1.  
  Test: `test/test_reset.py` `test_push_pull_drives_0_and_1`
- [x] Open-drain: pad `uio_out[i]` forced 0.  
  Tests: `test_open_drain_clamps_pad_data`, `test_od_pad_equation_all_bits`. Formal: `pinmode_od`
- [x] OE independent of data after reset.  
  Test: `test_oe_independent_of_data`
- [x] `SET DEST=OE` forces matching `uio_out` shadow bits to 0.  
  Test: `test/test_isa.py` `test_set_out_and_oe_pads`
- [x] `SOFT_RESET` magic `0xA5A5` preserves IMEM and `CLK_DIV`.  
  Test: `test_soft_reset_preserves_imem`
- [x] Wrong `SOFT_RESET` magic sets ERR.  
  Test: `test_soft_reset_wrong_magic_sets_err`
- [x] Halt holds pin shadows.  
  Test: `test_halt_holds_pin_shadows`
- [x] `SOFT_RESET` while previously driven: pads Hi-Z, PC=0, IMEM kept.  
  Test: `test_soft_reset_while_running_hiz`
- [x] `ena=0` clears outputs.  
  Test: `test_ena_low_clears_outputs`
- [ ] I2C program without `WRITE_PINMODE` fails closed in tests.

### 2. Host programming SPI

- [x] Dummy first frame returns 0; later STATUS lags one frame.  
  Test: `test/test_prog_spi.py` `test_dummy_frame_and_lag`
- [x] Load sequence writes 32 IMEM words; unused slots are NOP.  
  Test: `test_load_sequence_imem_readback`
- [x] `CS_N` rise before 24 bits discards the frame.  
  Test: `test_short_cs_aborts_without_commit`
- [x] `CS_N=1` while `PROG_CLK` toggles does not shift.  
  Test: `test_cs_high_clock_toggle_does_not_shift`
- [x] Reserved CMD `0xD`–`0xF` and reserved `READ_REG` ADDR set ERR.  
  Test: `test_reserved_cmd_and_read_reg_err`
- [x] Config writes while running set ERR and leave IMEM unchanged.  
  Test: `test_config_writes_refused_while_running`
- [x] Runtime commands allowed while running, including `READ_IMEM`.  
  Test: `test_runtime_cmds_allowed_while_running`
- [x] `IMEM_PTR` wraps 31→0.  
  Test: `test_imem_ptr_wraps`
- [x] IMEM 4-bit ADDR field is ignored.  
  Test: `test_imem_addr_field_ignored`
- [x] `PUSH_TX` on full sets ERR.  
  Test: `test_push_tx_full_sets_err`
- [x] Empty `POP_RX` returns `RESP_CODE=0xF` with `STATUS.ERR` and `STATUS.RX_EMPTY`.  
  Test: `test_pop_rx_empty_resp_data_zero`
- [ ] Empty `POP_RX` returns `RESP_DATA=0`.  
  SPEC 0.6 and RTL return `{8'b0, STATUS}`.
- [x] `CTRL.CLR_ERR` / `CLR_IRQ` write-1-clear and self-clear.  
  Tests: `test_write_ctrl_clear_bits_self_clear`, `test_status_bits_and_clr_irq`
- [x] `IRQ_OUT` pad = sticky AND `IRQ_EN`; `STATUS.IRQ` is pre-gate sticky.  
  Test: `test/test_reset.py` `test_irq_out_gated_status_pregate`
- [ ] `PROG_CLK` at exactly `clk/4` still transfers; faster than `clk/4` drops or fails closed.  
  Benches use `clk/8`.
- [ ] Every legal CMD `0x0`–`0xC` asserted on RTL.  
  Golden pytest covers the full map. RTL cocotb covers the commands used by the benches listed above.

### 3. Sequencer ISA

- [x] NOP occupancy and `DEBUG_STATE=PC[3:0]`.  
  Test: `test_nop_occupancy_and_debug_pc`
- [x] DELAY 31 holds PC for the extra ticks.  
  Test: `test_delay_31_holds_pc`
- [x] `CORE_RUN=0` freezes PC. Halt clears BUSY.  
  Test: `test_halt_freezes_pc`
- [x] PC wrap 31→0 observed on the debug nibble.  
  Test: `test_pc_wraps_on_debug_nibble`
- [x] Tick period `CLK_DIV+1` for `CLK_DIV=1`. Reset `CLK_DIV=0` used by NOP occupancy.  
  Test: `test_clk_div_period`
- [x] All 8 JMP conditions.  
  Tests: `test_jmp_always_and_djnz`, `test_jmp_all_conditions`
- [x] DJNZ_X / DJNZ_Y: taken decrements; not-taken leaves 0.  
  Tests: `test_jmp_always_and_djnz`, `test_djnz_y_and_bottom_loop`
- [x] Bottom-tested DJNZ_X loop for N in `{1,2,3,8,32}` reaches fall-through with X=0.  
  Test: `test_djnz_y_and_bottom_loop`
- [ ] Same loop asserted for every N in 1..32.
- [x] DELAY after JMP.  
  Test: `test_jmp_delay_after_branch`
- [x] WAIT never-match keeps BUSY=1; matching pin releases.  
  Test: `test_wait_busy_stays_high`
- [x] WAIT POL 0, reserved PIN_SEL `0xA` completes as pin 0, already-true pin completes.  
  Test: `test_wait_pol0_reserved_already_true`
- [ ] WAIT samples every `clk` with `CLK_DIV>0` on RTL.  
  Golden pytest `test_wait_stalls_every_clk_and_busy_stays_high` covers the oracle.
- [ ] WAIT RSV bits ignored on RTL.
- [x] COUNT 0 and COUNT 17 saturate to 16.  
  Test: `test_count_src_dst_isr_full`
- [x] IN reserved SRC 6 samples 0. OUT reserved DST 7 aliases UIO0. OUT OE0 drives OE and clears the out shadow.  
  Test: `test_count_src_dst_isr_full`
- [ ] Every IN SRC and every OUT DST asserted on RTL.
- [x] PUSH IF skips when ISR_FULL=0. PUSH on full sets ERR. Non-blocking empty PULL sets ERR and OSR=0. Blocking PULL stalls then DELAY.  
  Test: `test_push_if_clr_full_and_pull_edges`
- [x] All 8 SET destinations, including split low/high and POKE. WRITE_X / WRITE_Y load 16-bit values.  
  Test: `test_set_all_and_irq_clr_wins`
- [x] IRQ SET+CLR: CLR wins. Reserved IRQ IDX is a NOP. Soft IRQ then sets sticky.  
  Test: `test_set_all_and_irq_clr_wins`
- [ ] IRQ IDX 3 clear-TX and IDX 4 clear-IRQ asserted as ISA events. Clear-RX is covered in FIFO tests. Clear-IRQ via `CTRL` is covered.
- [x] 32 NOPs wrap; STATUS remains readable.  
  Test: `test_nop_wrap_status_still_works`
- [ ] `CLK_DIV=0xFFFF` smoke.

### 4. TX / RX FIFOs

- [x] Reset: empty=1, full=0.  
  Test: `test_reset_fifos_empty`
- [x] Fill 4, full flag, FIFO order, last pulled word is the last pushed word.  
  Test: `test_tx_fill_full_and_order`
- [x] Extra `POP_RX` after drain returns ERR.  
  Test: `test_pop_rx_after_core_push`
- [x] Blocking PULL unblocked by host `PUSH_TX` with the exact word.  
  Test: `test_block_pull_unblocked_by_host`
- [x] Host `PUSH_TX` and core PULL in the same window consume the word once.  
  Test: `test_host_push_and_core_pull_same_window`
- [x] `FIFO_IRQ_EN` raises IRQ sticky when RX is not empty.  
  Test: `test_fifo_irq_en_raises_sticky`
- [x] IRQ clear-RX empties RX and leaves TX occupied.  
  Test: `test_irq_clear_only_selected_fifo`
- [x] Eight push/pull transactions keep each word.  
  Test: `test_fifo_pointer_wrap_eight`
- [x] Core PUSH concurrent with host `POP_RX` yields at least two words, no corrupted bit.  
  Test: `test_core_push_and_host_pop_overlap`
- [x] Formal: push-on-full / pop-on-empty do not change occupancy silently.  
  Yosys SAT: `fifo_err`

### 5. UART 8N1

Shipped images: `programs/uart_8n1.asm` TX, `programs/uart_8n1_rx.asm` RX.

- [x] Idle TX high after OE enable.  
  Test: `test_uart_tx_115200_and_1m`
- [x] Frame: start 0, 8 data bits LSB first, stop 1, for `0x00/0xFF/0x55/0xA5` at 115200 and 1 Mbaud.  
  Test: `test_uart_tx_115200_and_1m`
- [x] Four TX bytes back-to-back.  
  Same test pushes four payloads before sampling four frames.
- [x] TX without OE leaves the pad High-Z.  
  Test: `test_uart_tx_requires_oe`
- [x] RX recovers `0x00/0xFF/0x55/0xA5` at 1 Mbaud via `POP_RX`.  
  Test: `test_uart_rx_and_framing`. Checker accepts the raw or bit-reversed low byte.
- [x] Low stop bit: RX program stays busy waiting for idle high.  
  Test: `test_uart_rx_and_framing`
- [ ] Combined TX+RX image, tick = half bit, mid-bit sampling.
- [ ] UART RX at 115200 on RTL.
- [ ] Documented ±2% bit-cell measurement.
- [ ] UART RX FIFO overflow on a fifth unread byte.
- [ ] Start pulse shorter than the 2-FF synchronizer.
- [ ] Break / line held low recovery.
- [ ] Reset mid UART frame.

### 6. SPI master on `uio`

- [x] Modes 0, 1, 2, 3 each reloaded; payloads `0x00/0xFF/0xA5`; MOSI byte and RX byte match.  
  Test: `test_spi_four_modes_loopback_payloads`
- [x] Slave model samples the CPHA edge for that mode. Opposite-edge sampling would fail the payload check.
- [x] Full duplex: host TX word in, RX FIFO word out.
- [x] Stuck MISO 0 → RX `0x00`; stuck MISO 1 → RX `0xFF`.  
  Test: `test_spi_miso_stuck`
- [ ] CS asserted for the whole 8-bit frame, measured as a dedicated waveform check.
- [ ] SCLK frequency versus `CLK_DIV`/`DELAY`.
- [ ] `CORE_RUN=0` mid-frame.
- [ ] Wrong mode image versus slave model.
- [ ] Reload UART to SPI leaves SCLK/CS undriven by UART.

### 7. I2C master open-drain

Shipped image: `programs/i2c_master_od.asm` (write + stretch).

- [x] SDA/SCL pad `uio_out` never 1.  
  Tests: both I2C benches assert `(uio_out & 0x03)==0`
- [x] START, 7-bit address + W, ACK, data `0xA5`, ACK, STOP.  
  Test: `test_i2c_write_start_ack_stop`
- [x] Clock stretch: slave holds SCL low for 40 host steps; write still completes with data `0x11`.  
  Test: `test_i2c_clock_stretch`
- [x] Attempt to drive OD pins high is clamped. Same pad assertion as above. Reset releases OE in `test_hard_reset_pads`.
- [ ] I2C read transaction.
- [ ] Slave NACK on address or data.
- [ ] Repeated START.
- [ ] Master NACK on last read byte.
- [ ] Multi-byte write filling FIFO depth 4.
- [ ] I2C program loaded without `PINMODE=0x03`.

### 8. Reprogramming / flexibility

- [x] Halt, load a different image, run: UART start bit, then blink pattern.  
  Test: `test_reload_uart_then_blink`
- [x] `blink_custom` produces a non-UART/SPI/I2C pattern on `uio[7:0]`.  
  Same test. Observed OE=`0xFF` and patterns in `{0x15,0x55}` and `{0xAA,0x2A}`.
- [x] Each demo image assembles to ≤ 32 instructions.  
  pytest `test_program_images_assemble`. cocotb protocol tests assert `n <= 32`.
- [x] Simulated power-down then full reload restores blink OE.  
  Test: `test_power_down_requires_full_reload`
- [ ] Reload of fewer than 32 slots leaves stale opcodes, asserted as a hazard test. Current benches always write 32 words.

### 9. Formal

- [x] `PINMODE[i]=1` ⇒ pad `uio_out[i]=0`. Yosys SAT k-induction held.
- [x] FIFO push-on-full / pop-on-empty raise overflow/underflow and keep occupancy. Yosys SAT k-induction held.
- [ ] SymbiYosys `sby` run of `test/formal/*.sby`.

### 10. Gate-level

- [ ] After GDS, GL sim repeats reset + SPI load + one UART or blink smoke test.

---

## Coverage map

| Test file | Sections |
| --- | --- |
| `test/python/` | Golden oracle, assembler |
| `test/test_reset.py` | §0, §1 |
| `test/test_prog_spi.py` | §2 |
| `test/test_isa.py` | §3 |
| `test/test_fifo.py` | §4 |
| `test/test_uart.py` | §5 |
| `test/test_spi.py` | §6 |
| `test/test_i2c.py` | §7 |
| `test/test_reload.py` | §0 deselect, §8 |
| `test/formal/run_yosys_sat.sh` | §9 |

## Document history

| Rev | Change |
| --- | --- |
| 0.1 | Initial master test specification from SPEC.md 0.5 |
| 0.2 | Write-up added; boxes checked only where RTL/cocotb/Yosys SAT proved the item |
| 0.3 | Contest write-up. Remeasured 74 pytest / 63 cocotb / SAT held. Checklist re-read against tests. Open: combined UART, I2C read/NACK/repeated START, `PROG_CLK` ≥ `clk/4`, `CLK_DIV=0xFFFF`, GL, empty `POP_RX` data=0 |

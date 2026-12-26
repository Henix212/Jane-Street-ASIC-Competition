# Architecture

This is the architecture document for the Jane Street / Tiny Tapeout entry LUMEN-4, top module `tt_um_Henix212_lumen`.

Implementation locks: [`SPEC.md`](../SPEC.md). Pin names: [`info.yaml`](../info.yaml). Contest rules: [`RULES.md`](../RULES.md). ISA: [`isa.md`](isa.md). Host load: [`programming.md`](programming.md). Tests: [`verification.md`](verification.md).

## What the chip is

A 32-word sequencer executes 16-bit microcode. A host loads that microcode over a dedicated SPI while `CORE_RUN=0`. After `CORE_RUN=1`, the core drives `uio` with cycle-counted pin timing.

UART, SPI, and I2C are not Verilog state machines. They are reloaded IMEM images. A custom pin pattern uses the same path.

```
 ui_in / uio_in
      |
      v
  2-FF sync ---- SPI slave (Mode 0, 24-bit)
      |                 |
      |                 v
      |           IMEM 32x16     TX FIFO 4x16     RX FIFO 4x16
      |                 |              |                 ^
      |                 v              v                 |
      +----------> sequencer ----> shifter (OSR/ISR) ----+
                        |
                        v
                 shadows + PINMODE
                        |
                        v
                     io_mux --> uo_out / uio_out / uio_oe
```

## RTL files

| File | Role |
| --- | --- |
| [`src/project.v`](../src/project.v) | Tiny Tapeout wrapper |
| [`src/lumen_core.v`](../src/lumen_core.v) | Reset/`ena`, SPI decode, FIFOs, IRQ/ERR |
| [`src/sync_2ff.v`](../src/sync_2ff.v) | 2-FF synchronizers |
| [`src/spi_slave.v`](../src/spi_slave.v) | Host programming SPI |
| [`src/imem.v`](../src/imem.v) | 32×16 instruction memory |
| [`src/fifo.v`](../src/fifo.v) | 4×16 FIFO |
| [`src/sequencer.v`](../src/sequencer.v) | PC, occupancy, WAIT/JMP/SET/IRQ |
| [`src/shifter.v`](../src/shifter.v) | OSR/ISR, IN/OUT, OE data |
| [`src/io_mux.v`](../src/io_mux.v) | PINMODE clamp and status packing |

Top module and tile size come from `info.yaml`: `tt_um_Henix212_lumen`, `8x4`, `clock_hz: 50000000`.

## Two pin roles

Host control uses dedicated pins:

- `ui_in[2:0]`: `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`
- `ui_in[3]`: `CORE_RUN`
- `uo_out[0]`: `PROG_MISO`
- `uo_out[1:3]`: `IRQ_OUT`, `BUSY`, `ERR_FLAG`
- `uo_out[7:4]`: `PC[3:0]`

Protocol traffic uses `uio[7:0]`. Typical mapping in the shipped demos:

| Pin | UART | SPI master | I2C master |
| --- | --- | --- | --- |
| `uio[0]` | TX | MOSI | SDA |
| `uio[1]` | RX | MISO | SCL |
| `uio[2]` | unused | SCLK | unused |
| `uio[3]` | unused | CS_N | unused |

`ui_in[5:4]` are extra protocol inputs. `ui_in[7:6]` (`BANK_SEL`) are consumed and unused.

This split keeps the programming SPI independent of the protocol under test. A protocol SPI master on `uio` is microcode. It is not the host SPI slave.

## Clock, CDC, divider

Every flop uses Tiny Tapeout `clk`. There is no `posedge PROG_CLK` domain.

Asynchronous pads enter through 2-FF synchronizers: programming SPI, `CORE_RUN`, `BANK_SEL`, `PROTO_IN_*`, and `uio_in`. Clocked SPI and sequencer logic sample the first synchronizer stage so the posedge sees the same pin value the golden model uses after that edge. Combinational pad logic uses the second stage.

Host `PROG_CLK` must be ≤ `clk/4`. Testbenches use `clk/8`.

`CLK_DIV` sets the instruction tick: one tick every `CLK_DIV+1` system clocks. Reset `CLK_DIV=0`, so one tick equals one `clk`. Firmware chooses the divider. A UART bit cell is not automatically one tick.

## Occupancy

While synchronized `CORE_RUN=0`, the sequencer is halted.

While `CORE_RUN=1`:

| Instruction | Occupancy |
| --- | --- |
| SET / JMP / IRQ / PUSH / PULL / NOP | 1 action tick + DELAY |
| IN / OUT | COUNT ticks + DELAY |
| WAIT | stall every `clk`, then DELAY ticks |
| Blocking PULL | stall until TX has a word, then DELAY |

`PC` is 5 bits and wraps 31→0. `DELAY` is 0..31 ticks. `BUSY=1` whenever synchronized `CORE_RUN=1` and the core is not in reset, including WAIT and blocking PULL.

WAIT at `clk` is intentional. A stretched I2C clock or a UART start edge can arrive between divided ticks. Sampling only on ticks would miss those edges when `CLK_DIV>0`.

## Memories

| Block | Size | Notes |
| --- | --- | --- |
| IMEM | 32 × 16 FF | Writable only when halted. 5-bit `PC` and `IMEM_PTR`. |
| TX FIFO | 4 × 16 FF | Host `PUSH_TX`; core `PULL`. |
| RX FIFO | 4 × 16 FF | Core `PUSH`; host `POP_RX`. |

SPEC storage estimate: about 652 FF for IMEM + FIFOs. That is an estimate, not a mapped IHP result.

This project stays FF-only. The contest allows SRAM. The SPEC lock is FF-only until a later revision. 32 words is enough for the shipped demos because each protocol is a separate reload, not one multi-protocol image. I2C write uses all 32 slots.

`rst_n` does not clear IMEM. Hosts must rewrite all 32 slots. `ena=0` wipes IMEM.

## PINMODE and OE

Each `uio[i]` is push-pull or open-drain.

- `PINMODE[i]=0`: OE=1 drives 0 or 1. OE=0 is High-Z.
- `PINMODE[i]=1`: pad `uio_out[i]` is forced 0. OE=1 pulls low. OE=0 releases. I2C pull-ups belong on the Pmod.

OE is independent of data. After reset, OE is 0, so a data write stays invisible until OE is set.

`SET OE` zeros the matching data-shadow bits. Programs that need both set OE first, then data, or use `SET POKE` for single data bits.

I2C microcode drives OE only. Hardware clamp keeps `uio_out` at 0 on OD pins even if the shadow is 1.

## FIFOs, IRQ, ERR

TX and RX FIFOs are independent, depth 4, width 16. Push on full or pop on empty sets sticky `ERR_FLAG` and does not overwrite.

IRQ sticky can come from software IRQ, `ERR_IRQ_EN`, or `FIFO_IRQ_EN` when RX is not empty. The pad is sticky AND `CTRL.IRQ_EN`. `STATUS.IRQ` is the pre-gate sticky.

## Reset, SOFT_RESET, power-down

| Event | Pads / PINMODE / PC / FIFOs | IMEM | CLK_DIV |
| --- | --- | --- | --- |
| `rst_n=0` | known SPEC §5.7 state | kept | cleared |
| `SOFT_RESET` magic `0xA5A5` | cleared | kept | kept |
| `ena=0` / deselect | wiped | wiped | wiped |

ASIC flops have no power-on-zero. `rst_n` is required. After Tiny Tapeout reselection the host must run the full §3.5 load.

Halt (`CORE_RUN=0`) freezes PC. Pin shadows hold. Halt does not force High-Z.

## Why this shape

The contest scores flexibility first. A small PIO-like core with WAIT, DJNZ, FIFOs, and open-drain OE can be retargeted by reload. The shipped set shows UART TX, UART RX, four SPI master modes, I2C write with stretch, and a non-serial blink.

Unique capabilities a programmer can use without RTL changes:

- WAIT sampled every `clk`
- DELAY in divided ticks
- DJNZ on X or Y
- Indexed pins through X/Y
- Split OE and data
- PINMODE open-drain clamp
- Deterministic occupancy

Limits that matter to a jury:

- IMEM is 32 words
- Reload after deselect
- Combined UART TX+RX image is not shipped
- I2C demo is write-only
- 50 MHz is a target, not a measured close
- GDS / precheck / gate-level are not in this tree yet

See [`verification.md`](verification.md) for what tests currently prove.

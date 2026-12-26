# Tests

Verification for LUMEN-4, top module `tt_um_Henix212_lumen`. Method and honest coverage: [`../docs/verification.md`](../docs/verification.md). Oracle: [`../sim/golden_model.py`](../sim/golden_model.py).

## Setup

From the repository root:

```
pip install -r test/requirements.txt
```

Requires Python 3, `pytest`, cocotb 2.1, and Icarus Verilog (`iverilog`, `vvp`).

## Golden-model pytest

```
PYTHONPATH=. pytest -q test/python
```

`test/python/` checks ISA encode/decode, golden pads, SPI frames, FIFOs, reset, and assembler round-trip. These tests run the golden model. They do not instantiate RTL.

## cocotb RTL

The Makefile uses `$(PWD)/../src`. Run it from `test/`:

```
cd test
make
python3 -m cocotb_tools.check_results results.xml
```

From the repository root, `cd test && make` is the same command.

Modules: `test_reset`, `test_prog_spi`, `test_isa`, `test_fifo`, `test_uart`, `test_spi`, `test_i2c`, `test_reload`.

[`host.py`](host.py) `DutHost` steps RTL and the golden model together. After each rising `clk`, pads `uo_out`, `uio_out`, and `uio_oe` are compared in the ReadOnly phase.

[`prog.py`](prog.py) loads `programs/*.asm` and packs FIFO words.

Protocol benches reload IMEM images:

| File | What it drives |
| --- | --- |
| [`test_uart.py`](test_uart.py) | UART TX 115200 and 1 Mbaud; UART RX 1 Mbaud and a low stop bit |
| [`test_spi.py`](test_spi.py) | Four reloaded SPI master modes and stuck MISO |
| [`test_i2c.py`](test_i2c.py) | I2C write, ACK, STOP, clock stretch, OD pads |
| [`test_reload.py`](test_reload.py) | UART then blink reload; `ena=0` wipe then full reload |

Host SPI in these benches uses `PROG_CLK = clk/8` (`SPI_HALF_CYCLES = 4`). SPEC limit is `PROG_CLK <= clk/4`.

Waveforms: [`tb.v`](tb.v) dumps `tb.fst`.

```
gtkwave tb.fst
surfer tb.fst
```

## Formal

```
test/formal/run_yosys_sat.sh
```

Yosys SAT k-induction checks:

- [`formal/pinmode_od.v`](formal/pinmode_od.v): `PINMODE[i]=1` forces pad `uio_out[i]=0`
- [`formal/fifo_err.v`](formal/fifo_err.v): push-on-full / pop-on-empty raise overflow/underflow and keep occupancy

SymbiYosys jobs [`formal/pinmode_od.sby`](formal/pinmode_od.sby) and [`formal/fifo_err.sby`](formal/fifo_err.sby) are in the tree for a machine that has `sby`.

## Gate-level

After a Tiny Tapeout GDS build, copy the gate-level netlist to `test/gate_level_netlist.v`, set `PDK_ROOT`, then:

```
cd test
make GATES=yes
```

This step needs the IHP cell models. It is ready in the Makefile. It has not been run in this repository snapshot.

## Files

| Path | Role |
| --- | --- |
| `test/python/` | Golden-model pytest |
| `test/host.py` | GoldenHost and DutHost lockstep |
| `test/prog.py` | Assemble and FIFO packing |
| `test/tb.v` | DUT instance and FST dump |
| `test/Makefile` | cocotb / Icarus |
| `test/formal/` | Yosys SAT and `.sby` jobs |
| `sim/golden_model.py` | Cycle-accurate oracle |
| `programs/` | Reloaded IMEM images |

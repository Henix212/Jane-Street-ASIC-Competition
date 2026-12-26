# LUMEN-4

Tiny Tapeout datasheet for `tt_um_Henix212_lumen`. Pin names match [`info.yaml`](../info.yaml). Longer docs: [`architecture.md`](architecture.md), [`isa.md`](isa.md), [`programming.md`](programming.md), [`verification.md`](verification.md). Architecture lock: [`../SPEC.md`](../SPEC.md) rev 1.0.

## How it works

This 8x4 design is a compact sequencer. A host loads 16-bit microcode over `PROG_CLK`, `PROG_MOSI`, and `PROG_CS_N` while `CORE_RUN` is low. The core then bit-bangs UART, SPI, I2C, or a custom pin pattern on `uio`.

Protocol support comes from reloaded IMEM, not from hardcoded UART/SPI/I2C state machines.

Storage is flip-flop only: IMEM 32×16, TX/RX FIFOs 4×16. Target clock 50 MHz. All flops use Tiny Tapeout `clk`. `rst_n` restores a known state. IMEM survives `rst_n` and must be rewritten. Deselect (`ena=0`) wipes IMEM; reload after reselection with the sequence in [`programming.md`](programming.md).

`PINMODE[i]=1` forces pad `uio_out[i]=0` for open-drain. I2C needs Pmod pull-ups. OE is independent of data.

## Pinout

| Pin | Name |
| --- | --- |
| `ui[0]` | `PROG_CLK` |
| `ui[1]` | `PROG_MOSI` |
| `ui[2]` | `PROG_CS_N` |
| `ui[3]` | `CORE_RUN` |
| `ui[4]` | `PROTO_IN_0` |
| `ui[5]` | `PROTO_IN_1` |
| `ui[6]` | `BANK_SEL_0` |
| `ui[7]` | `BANK_SEL_1` |
| `uo[0]` | `PROG_MISO` |
| `uo[1]` | `IRQ_OUT` |
| `uo[2]` | `BUSY` |
| `uo[3]` | `ERR_FLAG` |
| `uo[4]` | `DEBUG_STATE_0` (`PC[0]`) |
| `uo[5]` | `DEBUG_STATE_1` (`PC[1]`) |
| `uo[6]` | `DEBUG_STATE_2` (`PC[2]`) |
| `uo[7]` | `DEBUG_STATE_3` (`PC[3]`) |
| `uio[0]` | `CH0` (TX / MOSI / SDA) |
| `uio[1]` | `CH1` (RX / MISO / SCL) |
| `uio[2]` | `CH2` (SCLK) |
| `uio[3]` | `CH3` (CS_N) |
| `uio[4]` | `CH4` (AUX_0) |
| `uio[5]` | `CH5` (AUX_1) |
| `uio[6]` | `CH6` (AUX_2) |
| `uio[7]` | `CH7` (AUX_3) |

`BANK_SEL` is consumed and unused.

## How to test

From the repo root:

```
pip install -r test/requirements.txt
PYTHONPATH=. pytest -q test/python
cd test && make
```

Requires `iverilog` and cocotb. Details: [`../test/README.md`](../test/README.md).

Host load: halt, dummy SPI frame, 32 IMEM writes, `CLK_DIV`, `PINMODE`, then `CORE_RUN=1`. `PROG_CLK` must be ≤ `clk/4`.

Assemble a demo:

```
python3 tools/asm.py programs/blink_custom.asm
```

## External hardware

Pmod with I2C pull-ups. Optional SPI host and logic analyzer. No analog pads.

## Status

RTL and cocotb tests are in the repository. GDS, precheck, and gate-level simulation are produced by the Tiny Tapeout GitHub Actions flow and are not claimed complete in this datasheet until those jobs pass. Measured verification status: [`verification.md`](verification.md).

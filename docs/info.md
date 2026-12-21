<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This project is an 8x4 Tiny Tapeout design for a reprogrammable protocol emulator. The intended architecture is a compact sequencer that runs 16-bit microcode loaded over a dedicated programming SPI (`PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`) while `CORE_RUN` is low, then executes that program to bit-bang UART, SPI, I2C, or custom protocols on the `uio` pins.

The current RTL top is `tt_um_Henix212_proto_emu`. It is still a synthesizable stub: `uo_out` is the 8-bit sum of `ui_in` and `uio_in`, and the bidirectional pins are held as inputs (`uio_oe = 0`, `uio_out = 0`). The sequencer, instruction memory, FIFOs, and protocol engines described in `SPEC.md` are not implemented yet.

Pin roles from `info.yaml`:

- `ui[0:2]`: programming SPI (`PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`)
- `ui[3]`: `CORE_RUN`
- `ui[4:5]`: dedicated protocol inputs
- `ui[6:7]`: bank select
- `uo[0]`: `PROG_MISO`
- `uo[1:3]`: `IRQ_OUT`, `BUSY`, `ERR_FLAG`
- `uo[4:7]`: debug state
- `uio[0:7]`: protocol channels (`TX/MOSI/SDA`, `RX/MISO/SCL`, `SCLK`, `CS_N`, `AUX_0..3`)

## How to test

The current RTL simulation uses the Tiny Tapeout cocotb harness in `test/`.

1. Install iverilog and the Python packages in `test/requirements.txt`.
2. From `test/`, run `make -B`.
3. `test/test.py` drives `clk`, applies reset on `rst_n`, then sets `ui_in = 20` and `uio_in = 30`.
4. The stub is expected to produce `uo_out == 50`.

When the emulator is implemented, replace that check with UART, SPI, and I2C tests against the programming interface and protocol pins.

## External hardware

None required for the current stub. A later protocol bring-up can use a host MCU or USB-SPI adapter on the programming pins, plus a logic analyzer on `uio` and the debug outputs.
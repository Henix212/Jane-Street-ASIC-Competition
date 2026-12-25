#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Emit the SPEC §3.5 host SPI load sequence as 24-bit frames.

This is a host-side helper. Drive frames Mode 0, MSB first, PROG_CLK <= clk/4.
Responses lag by one frame. No RP2350 driver is required in this repository.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sim import isa
from tools.asm import assemble_file
from tools.disasm import parse_hex


def frames(image, clk_div=0, pinmode=0, tx_words=None, x=None, y=None, ctrl=None):
    if len(image) != isa.IMEM_WORDS:
        raise ValueError("image must contain 32 words")
    seq = [isa.SPI_DUMMY_FRAME]
    seq.append(isa.encode_spi(isa.CMD_SET_IMEM_PTR, 0, 0))
    for word in image:
        seq.append(isa.encode_spi(isa.CMD_WRITE_IMEM, 0, word))
    seq.append(isa.encode_spi(isa.CMD_WRITE_CLK_DIV, 0, clk_div & 0xFFFF))
    if x is not None:
        seq.append(isa.encode_spi(isa.CMD_WRITE_X, 0, x & 0xFFFF))
    if y is not None:
        seq.append(isa.encode_spi(isa.CMD_WRITE_Y, 0, y & 0xFFFF))
    seq.append(isa.encode_spi(isa.CMD_WRITE_PINMODE, 0, pinmode & 0xFF))
    if ctrl is not None:
        seq.append(isa.encode_spi(isa.CMD_WRITE_CTRL, 0, ctrl & 0xFF))
    if tx_words:
        for word in tx_words:
            seq.append(isa.encode_spi(isa.CMD_PUSH_TX, 0, word & 0xFFFF))
    return seq


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help=".hex image or .asm source")
    parser.add_argument("--clk-div", type=lambda s: int(s, 0), default=None)
    parser.add_argument("--pinmode", type=lambda s: int(s, 0), default=None)
    parser.add_argument("--tx", action="append", default=[], type=lambda s: int(s, 0))
    args = parser.parse_args(argv)
    path = Path(args.image)
    if path.suffix == ".asm":
        image, meta, _ = assemble_file(path)
        clk_div = meta["clk_div"] if args.clk_div is None else args.clk_div
        pinmode = meta["pinmode"] if args.pinmode is None else args.pinmode
    else:
        image = parse_hex(path.read_text())
        if len(image) < isa.IMEM_WORDS:
            image = image + [isa.NOP] * (isa.IMEM_WORDS - len(image))
        clk_div = 0 if args.clk_div is None else args.clk_div
        pinmode = 0 if args.pinmode is None else args.pinmode
    for frame in frames(image, clk_div=clk_div, pinmode=pinmode, tx_words=args.tx):
        print(f"{frame:06X}")
    print("# after the last frame, drive CORE_RUN=1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Disassemble 16-bit protocol-emulator instruction words."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sim import isa

JMP_NAME = {
    isa.JMP_ALWAYS: "ALWAYS",
    isa.JMP_X_ZERO: "X_ZERO",
    isa.JMP_Y_ZERO: "Y_ZERO",
    isa.JMP_DJNZ_X: "DJNZ_X",
    isa.JMP_PIN_HIGH: "PIN_HIGH",
    isa.JMP_PIN_LOW: "PIN_LOW",
    isa.JMP_OSR_EMPTY: "OSR_EMPTY",
    isa.JMP_DJNZ_Y: "DJNZ_Y",
}
IN_NAME = {
    isa.IN_UIO0: "UIO0",
    isa.IN_UIO1: "UIO1",
    isa.IN_UIO_Y: "UIO_Y",
    isa.IN_PROTO0: "PROTO0",
    isa.IN_PROTO1: "PROTO1",
    isa.IN_UIO_X: "UIO_X",
}
OUT_NAME = {
    isa.OUT_UIO0: "UIO0",
    isa.OUT_UIO1: "UIO1",
    isa.OUT_UIO_Y: "UIO_Y",
    isa.OUT_OE0: "OE0",
    isa.OUT_OE_Y: "OE_Y",
    isa.OUT_UIO_X: "UIO_X",
    isa.OUT_OE_X: "OE_X",
    isa.OUT_RESERVED: "UIO0",
}
SET_NAME = {
    isa.SET_OUT_LO: "OUT_LO",
    isa.SET_OE_LO: "OE_LO",
    isa.SET_OUT_HI: "OUT_HI",
    isa.SET_OE_HI: "OE_HI",
    isa.SET_X: "X",
    isa.SET_Y: "Y",
    isa.SET_JMP_PIN: "JMP_PIN",
    isa.SET_POKE: "POKE",
}
IRQ_NAME = {
    isa.IRQ_SOFT: "SOFT",
    isa.IRQ_ERR: "ERR",
    isa.IRQ_CLR_RX: "RX",
    isa.IRQ_CLR_TX: "TX",
    isa.IRQ_CLR_IRQ: "IRQ",
}


def _delay(delay):
    return f" DELAY {delay}" if delay else ""


def disasm_word(word):
    opcode, delay, operands = isa.decode_insn(word)
    if opcode == isa.OP_JMP:
        cond = JMP_NAME.get((operands >> 5) & 7, "?")
        return f"JMP {cond}, {operands & 0x1F}{_delay(delay)}"
    if opcode == isa.OP_WAIT:
        pol = (operands >> 7) & 1
        pin = (operands >> 3) & 0xF
        return f"WAIT {pol}, {pin}{_delay(delay)}"
    if opcode == isa.OP_IN:
        src = IN_NAME.get((operands >> 5) & 7, str((operands >> 5) & 7))
        return f"IN {src}, {operands & 0x1F}{_delay(delay)}"
    if opcode == isa.OP_OUT:
        dst = OUT_NAME.get((operands >> 5) & 7, str((operands >> 5) & 7))
        return f"OUT {dst}, {operands & 0x1F}{_delay(delay)}"
    if opcode == isa.OP_PUSH:
        flags = []
        if operands & 0x80:
            flags.append("IF")
        if operands & 0x40:
            flags.append("CLR")
        extra = (" " + " ".join(flags)) if flags else ""
        return f"PUSH{extra}{_delay(delay)}"
    if opcode == isa.OP_PULL:
        blk = " BLOCK" if operands & 0x80 else ""
        return f"PULL{blk}{_delay(delay)}"
    if opcode == isa.OP_SET:
        dest = SET_NAME.get((operands >> 5) & 7, "?")
        return f"SET {dest}, {operands & 0x1F}{_delay(delay)}"
    if word == isa.NOP or (opcode == isa.OP_IRQ and (operands & 0xC0) == 0):
        return "NOP" if delay == 0 else f"DELAY {delay}"
    clr = " CLR" if operands & 0x80 else ""
    set_ = " SET" if operands & 0x40 else ""
    idx = IRQ_NAME.get((operands >> 3) & 7, str((operands >> 3) & 7))
    return f"IRQ{clr}{set_} {idx}{_delay(delay)}"


def parse_hex(text):
    words = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words.append(int(line, 16) & 0xFFFF)
    return words


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hexfile")
    args = parser.parse_args(argv)
    words = parse_hex(Path(args.hexfile).read_text())
    for i, word in enumerate(words):
        print(f"{i:02d}  {word:04X}  {disasm_word(word)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

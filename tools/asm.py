#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Assemble protocol-emulator microcode. SPEC §4. Images are padded to 32 words."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sim import isa

JMP_COND = {
    "ALWAYS": isa.JMP_ALWAYS,
    "X_ZERO": isa.JMP_X_ZERO,
    "Y_ZERO": isa.JMP_Y_ZERO,
    "DJNZ_X": isa.JMP_DJNZ_X,
    "DJNZ": isa.JMP_DJNZ_X,
    "PIN_HIGH": isa.JMP_PIN_HIGH,
    "PIN_LOW": isa.JMP_PIN_LOW,
    "OSR_EMPTY": isa.JMP_OSR_EMPTY,
    "DJNZ_Y": isa.JMP_DJNZ_Y,
}

IN_SRC = {
    "UIO0": isa.IN_UIO0,
    "UIO1": isa.IN_UIO1,
    "UIO_Y": isa.IN_UIO_Y,
    "PROTO0": isa.IN_PROTO0,
    "PROTO1": isa.IN_PROTO1,
    "UIO_X": isa.IN_UIO_X,
}

OUT_DST = {
    "UIO0": isa.OUT_UIO0,
    "UIO1": isa.OUT_UIO1,
    "UIO_Y": isa.OUT_UIO_Y,
    "OE0": isa.OUT_OE0,
    "OE_Y": isa.OUT_OE_Y,
    "UIO_X": isa.OUT_UIO_X,
    "OE_X": isa.OUT_OE_X,
}

SET_DEST = {
    "OUT_LO": isa.SET_OUT_LO,
    "OE_LO": isa.SET_OE_LO,
    "OUT_HI": isa.SET_OUT_HI,
    "OE_HI": isa.SET_OE_HI,
    "X": isa.SET_X,
    "Y": isa.SET_Y,
    "JMP_PIN": isa.SET_JMP_PIN,
    "POKE": isa.SET_POKE,
}

WAIT_PIN = {
    "UIO0": 0,
    "UIO1": 1,
    "UIO2": 2,
    "UIO3": 3,
    "UIO4": 4,
    "UIO5": 5,
    "UIO6": 6,
    "UIO7": 7,
    "PROTO0": 8,
    "PROTO1": 9,
}

IRQ_IDX = {
    "SOFT": isa.IRQ_SOFT,
    "ERR": isa.IRQ_ERR,
    "RX": isa.IRQ_CLR_RX,
    "TX": isa.IRQ_CLR_TX,
    "IRQ": isa.IRQ_CLR_IRQ,
}


class AsmError(ValueError):
    pass


def _int(token):
    token = token.strip().rstrip(",")
    return int(token, 0)


def _split_delay(tokens):
    delay = 0
    if len(tokens) >= 2 and tokens[-2].upper() == "DELAY":
        delay = _int(tokens[-1])
        tokens = tokens[:-2]
    elif tokens and tokens[-1].upper().startswith("DELAY="):
        delay = _int(tokens[-1].split("=", 1)[1])
        tokens = tokens[:-1]
    if delay < 0 or delay > 31:
        raise AsmError(f"DELAY {delay} out of range 0..31")
    return tokens, delay


def _need(tokens, n, what):
    if len(tokens) < n:
        raise AsmError(f"{what} needs {n} operands")


def encode_line(op, tokens, labels, pc):
    tokens, delay = _split_delay(tokens)
    op = op.upper()
    if op in ("NOP",):
        return isa.insn_nop(delay)
    if op == "DELAY":
        _need(tokens, 1, "DELAY")
        return isa.insn_nop(_int(tokens[0]))
    if op == "JMP":
        _need(tokens, 2, "JMP")
        cond = JMP_COND.get(tokens[0].upper())
        if cond is None:
            raise AsmError(f"unknown JMP cond {tokens[0]}")
        target = tokens[1]
        if target.upper() in labels or not _is_number(target):
            if target not in labels:
                raise AsmError(f"unknown label {target}")
            addr = labels[target]
        else:
            addr = _int(target)
        return isa.insn_jmp(cond, addr, delay)
    if op == "WAIT":
        _need(tokens, 2, "WAIT")
        pol = _int(tokens[0])
        pin = WAIT_PIN.get(tokens[1].upper())
        if pin is None:
            pin = _int(tokens[1])
        return isa.insn_wait(pol, pin, delay)
    if op == "IN":
        _need(tokens, 2, "IN")
        src = IN_SRC.get(tokens[0].upper())
        if src is None:
            src = _int(tokens[0])
        return isa.insn_in(src, _int(tokens[1]), delay)
    if op == "OUT":
        _need(tokens, 2, "OUT")
        dst = OUT_DST.get(tokens[0].upper())
        if dst is None:
            dst = _int(tokens[0])
        return isa.insn_out(dst, _int(tokens[1]), delay)
    if op == "PUSH":
        flags = {t.upper() for t in tokens}
        return isa.insn_push(int("IF" in flags), int("CLR" in flags), delay)
    if op == "PULL":
        block = 1 if tokens and tokens[0].upper() in ("BLOCK", "BLK") else 0
        if tokens and tokens[0].upper() in ("NOBLOCK", "0"):
            block = 0
        if tokens and _is_number(tokens[0]):
            block = _int(tokens[0]) & 1
        return isa.insn_pull(block, delay)
    if op == "SET":
        _need(tokens, 2, "SET")
        dest = SET_DEST.get(tokens[0].upper())
        if dest is None:
            dest = _int(tokens[0])
        return isa.insn_set(dest, _int(tokens[1]), delay)
    if op == "IRQ":
        flags = [t.upper() for t in tokens]
        clr = int("CLR" in flags)
        set_ = int("SET" in flags)
        idx = 0
        for t in flags:
            if t in IRQ_IDX:
                idx = IRQ_IDX[t]
            elif _is_number(t):
                idx = _int(t)
        return isa.insn_irq(clr, set_, idx, delay)
    raise AsmError(f"unknown opcode {op} at pc {pc}")


def _is_number(token):
    try:
        _int(token)
        return True
    except ValueError:
        return False


def parse_source(text):
    labels = {}
    pending = []
    pc = 0
    meta = {"clk_div": 0, "pinmode": 0}
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if line.upper().startswith(".CLK_DIV"):
            meta["clk_div"] = _int(line.split(None, 1)[1])
            continue
        if line.upper().startswith(".PINMODE"):
            meta["pinmode"] = _int(line.split(None, 1)[1])
            continue
        if line.endswith(":"):
            name = line[:-1].strip()
            if not name:
                raise AsmError(f"empty label at line {lineno}")
            labels[name] = pc
            continue
        if ":" in line.split()[0]:
            name, rest = line.split(":", 1)
            labels[name.strip()] = pc
            line = rest.strip()
            if not line:
                continue
        pending.append((lineno, pc, line))
        pc += 1
        if pc > isa.IMEM_WORDS:
            raise AsmError(f"program longer than {isa.IMEM_WORDS} instructions")
    words = []
    for lineno, pc, line in pending:
        parts = line.replace(",", " ").split()
        try:
            words.append(encode_line(parts[0], parts[1:], labels, pc))
        except AsmError as exc:
            raise AsmError(f"line {lineno}: {exc}") from exc
    image = [isa.NOP] * isa.IMEM_WORDS
    image[: len(words)] = words
    return image, meta, len(words)


def assemble(text):
    image, _, _ = parse_source(text)
    return image


def assemble_file(path):
    return parse_source(Path(path).read_text())


def format_hex(image):
    return "\n".join(f"{word:04X}" for word in image) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("-o", "--output")
    args = parser.parse_args(argv)
    image, meta, n = assemble_file(args.source)
    out = format_hex(image)
    if args.output:
        Path(args.output).write_text(out)
    else:
        sys.stdout.write(out)
    sys.stderr.write(
        f"{n} instructions, clk_div={meta['clk_div']}, pinmode={meta['pinmode']:#04x}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

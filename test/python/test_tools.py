# SPDX-License-Identifier: Apache-2.0
"""Assembler / disassembler roundtrip and upload frame checks."""

from pathlib import Path

from sim import isa
from tools.asm import assemble, assemble_file, parse_source
from tools.disasm import disasm_word, parse_hex
from tools.upload import frames

ROOT = Path(__file__).resolve().parents[2]


def test_nop_and_delay_roundtrip():
    image = assemble("NOP\nDELAY 5\n")
    assert image[0] == isa.NOP
    assert image[1] == isa.insn_nop(5)
    assert all(word == isa.NOP for word in image[2:])
    assert disasm_word(image[0]) == "NOP"
    assert disasm_word(image[1]) == "DELAY 5"


def test_label_jmp_and_set():
    src = """
    SET X, 3
loop:
    SET Y, 1
    JMP DJNZ_X, loop
    """
    image = assemble(src)
    assert image[0] == isa.insn_set(isa.SET_X, 3)
    assert image[2] == isa.insn_jmp(isa.JMP_DJNZ_X, 1)


def test_reject_more_than_32():
    src = "\n".join(["NOP"] * 33)
    try:
        assemble(src)
    except ValueError as exc:
        assert "32" in str(exc)
    else:
        raise AssertionError("expected overflow")


def test_program_images_assemble():
    programs = sorted((ROOT / "programs").glob("*.asm"))
    assert programs
    for path in programs:
        image, meta, n = assemble_file(path)
        assert n <= 32
        assert len(image) == 32
        rebuilt = parse_hex("\n".join(f"{w:04X}" for w in image))
        assert rebuilt == image
        seq = frames(image, clk_div=meta["clk_div"], pinmode=meta["pinmode"])
        assert seq[0] == isa.SPI_DUMMY_FRAME
        assert len(seq) >= 2 + 32 + 2

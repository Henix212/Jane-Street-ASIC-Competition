# SPDX-License-Identifier: Apache-2.0
"""cocotb sequencer ISA tests. Not in CI until RTL replaces the echo stub."""

import cocotb

from host import boot_dut
from sim import isa


def _pc(dut):
    return (int(dut.uo_out.value) >> 4) & 0xF


@cocotb.test()
async def test_nop_occupancy_and_debug_pc(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.insn_nop(0), isa.insn_nop(0), isa.NOP])
    host.set_run(1)
    await host.clocks(2)  # CORE_RUN visible; first NOP retires
    assert _pc(dut) == 1
    await host.clocks(1)
    assert _pc(dut) == 2


@cocotb.test()
async def test_delay_31_holds_pc(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.insn_nop(31), isa.NOP])
    host.set_run(1)
    await host.clocks(2)  # 2-FF: CORE_RUN becomes visible, first tick executes
    assert _pc(dut) == 0
    await host.clocks(30)
    assert _pc(dut) == 0
    await host.clocks(1)
    assert _pc(dut) == 1


@cocotb.test()
async def test_halt_freezes_pc(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.NOP] * 8)
    await host.start()
    await host.clocks(4)
    await host.halt()
    pc = _pc(dut)
    await host.clocks(8)
    assert _pc(dut) == pc
    assert (int(dut.uo_out.value) >> 2) & 1 == 0


@cocotb.test()
async def test_pc_wraps_on_debug_nibble(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.NOP] * 32)
    await host.start()
    # After start(), CORE_RUN is visible and several NOPs have already run.
    # Run long enough to wrap past 16 so DEBUG_STATE returns to a low nibble.
    seen_high = False
    for _ in range(40):
        await host.step()
        nibble = _pc(dut)
        if nibble >= 8:
            seen_high = True
        if seen_high and nibble == 0:
            break
    else:
        raise AssertionError("PC debug nibble did not wrap 31 -> 0")


@cocotb.test()
async def test_jmp_always_and_djnz(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_X, 2),
            isa.insn_jmp(isa.JMP_DJNZ_X, 1),
            isa.insn_jmp(isa.JMP_ALWAYS, 4),
            isa.NOP,
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(12)
    assert _pc(dut) == 4 or _pc(dut) == 5


@cocotb.test()
async def test_wait_busy_stays_high(dut):
    host = await boot_dut(dut)
    host.proto0 = 0
    await host.load_sequence([isa.insn_wait(1, isa.WAIT_PIN_PROTO0), isa.NOP])
    await host.start()
    await host.clocks(12)
    assert _pc(dut) == 0
    assert (int(dut.uo_out.value) >> 2) & 1 == 1
    host.proto0 = 1
    await host.clocks(6)
    assert _pc(dut) >= 1


@cocotb.test()
async def test_set_out_and_oe_pads(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x15),
            isa.insn_set(isa.SET_OE_LO, 0x0A),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(8)
    # SET OE_LO forces the matching out-shadow bits to 0 (SPEC §4.9).
    assert (int(dut.uio_oe.value) & 0x1F) == 0x0A
    assert (int(dut.uio_out.value) & 0x0A) == 0


@cocotb.test()
async def test_in_out_shift_and_osr_empty_jmp(dut):
    host = await boot_dut(dut)
    host.uio_in = 0x01
    await host.transact(isa.CMD_PUSH_TX, 0, 0x8000)
    await host.load_sequence(
        [
            isa.insn_pull(0),
            isa.insn_out(isa.OUT_UIO0, 1),
            isa.insn_jmp(isa.JMP_OSR_EMPTY, 4),
            isa.NOP,
            isa.insn_in(isa.IN_UIO0, 1),
            isa.NOP,
        ]
    )
    await host.transact(isa.CMD_WRITE_PINMODE, 0, 0)
    host.uio_in = 0x01
    await host.start()
    await host.clocks(10)
    code, _, osr = await host.read_reg(isa.REG_OSR)
    assert code == isa.CMD_READ_REG
    code, _, isr = await host.read_reg(isa.REG_ISR)
    assert isr & 1 == 1
    assert osr == 0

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
    reached_target = False
    for _ in range(16):
        await host.step()
        if _pc(dut) == 4:
            reached_target = True
            break
    assert reached_target
    await host.halt()
    _, _, x = await host.read_reg(isa.REG_X)
    assert (x & 0xFFFF) == 0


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


@cocotb.test()
async def test_clk_div_period(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.NOP, isa.NOP, isa.NOP], clk_div=1)
    host.set_run(1)
    await host.clocks(2)
    assert _pc(dut) == 1
    await host.clocks(1)
    assert _pc(dut) == 1
    await host.clocks(1)
    assert _pc(dut) == 2


@cocotb.test()
async def test_jmp_all_conditions(dut):
    host = await boot_dut(dut)
    host.uio_in = 0x01
    await host.load_sequence(
        [
            isa.insn_jmp(isa.JMP_X_ZERO, 2),
            isa.NOP,
            isa.insn_set(isa.SET_Y, 3),
            isa.insn_jmp(isa.JMP_Y_ZERO, 5),
            isa.NOP,
            isa.insn_jmp(isa.JMP_ALWAYS, 6),
            isa.insn_set(isa.SET_JMP_PIN, 0),
            isa.insn_jmp(isa.JMP_PIN_HIGH, 9),
            isa.NOP,
            isa.insn_jmp(isa.JMP_PIN_LOW, 11),
            isa.NOP,
            isa.insn_jmp(isa.JMP_OSR_EMPTY, 12),
            isa.insn_jmp(isa.JMP_ALWAYS, 12),
        ],
        x=0,
        y=3,
    )
    host.set_run(1)
    await host.clocks(2)
    seen = set()
    for _ in range(24):
        seen.add(_pc(dut))
        if 12 in seen:
            break
        await host.step()
    assert 2 in seen
    assert 6 in seen
    assert 9 in seen
    assert 12 in seen
    await host.halt()
    _, _, x = await host.read_reg(isa.REG_X)
    _, _, y = await host.read_reg(isa.REG_Y)
    assert x == 0
    assert y == 3


@cocotb.test()
async def test_djnz_y_and_bottom_loop(dut):
    host = await boot_dut(dut)
    for n in (1, 2, 3, 8, 32):
        await host.halt()
        await host.load_imem(
            [
                isa.insn_set(isa.SET_X, (n - 1) & 0x1F),
                isa.insn_set(isa.SET_Y, 0),
                isa.insn_jmp(isa.JMP_DJNZ_X, 1),
                isa.NOP,
            ]
        )
        if n > 32:
            raise AssertionError("n")
        host.set_run(1)
        reached = False
        for _ in range(n * 4 + 16):
            await host.step()
            if _pc(dut) == 3:
                reached = True
                break
        await host.halt()
        _, _, x = await host.read_reg(isa.REG_X)
        assert reached, n
        assert x == 0

    await host.load_sequence(
        [
            isa.insn_set(isa.SET_Y, 1),
            isa.insn_jmp(isa.JMP_DJNZ_Y, 1),
            isa.NOP,
        ]
    )
    host.set_run(1)
    await host.clocks(12)
    await host.halt()
    _, _, y = await host.read_reg(isa.REG_Y)
    assert y == 0


@cocotb.test()
async def test_jmp_delay_after_branch(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [isa.insn_jmp(isa.JMP_ALWAYS, 5, delay=2)] + [isa.NOP] * 6
    )
    host.set_run(1)
    await host.clocks(2)
    assert _pc(dut) == 0
    await host.clocks(2)
    assert _pc(dut) == 5


@cocotb.test()
async def test_wait_pol0_reserved_already_true(dut):
    host = await boot_dut(dut)
    host.proto0 = 1
    await host.load_sequence([isa.insn_wait(0, isa.WAIT_PIN_PROTO0), isa.NOP])
    await host.start()
    await host.clocks(8)
    assert _pc(dut) == 0
    host.proto0 = 0
    await host.clocks(6)
    assert _pc(dut) >= 1

    await host.halt()
    await host.load_sequence([isa.insn_wait(0, 0xA), isa.NOP])
    await host.start()
    await host.clocks(8)
    assert _pc(dut) >= 1

    await host.halt()
    host.proto0 = 1
    await host.load_sequence([isa.insn_wait(1, isa.WAIT_PIN_PROTO0), isa.NOP])
    await host.settle()
    await host.start()
    await host.clocks(6)
    assert _pc(dut) >= 1


@cocotb.test()
async def test_count_src_dst_isr_full(dut):
    host = await boot_dut(dut)
    host.uio_in = 0x01
    await host.load_sequence([isa.insn_in(isa.IN_UIO0, 0)])
    await host.start()
    await host.clocks(20)
    await host.halt()
    _, _, isr = await host.read_reg(isa.REG_ISR)
    assert isr == 0xFFFF

    await host.transact(isa.CMD_SOFT_RESET, 0, isa.SOFT_RESET_MAGIC)
    await host.load_sequence([isa.insn_in(isa.IN_RESERVED_6, 1)])
    host.uio_in = 0xFF
    await host.start()
    await host.clocks(6)
    await host.halt()
    _, _, isr = await host.read_reg(isa.REG_ISR)
    assert isr == 0

    await host.pulse_rst()
    await host.load_sequence([isa.insn_pull(0), isa.insn_out(isa.OUT_OE0, 1), isa.NOP])
    await host.transact(isa.CMD_PUSH_TX, 0, 0x8000)
    await host.start()
    await host.clocks(8)
    assert int(dut.uio_oe.value) & 1
    assert (int(dut.uio_out.value) & 1) == 0
    await host.halt()
    _, _, osr = await host.read_reg(isa.REG_OSR)
    assert osr == 0

    await host.pulse_rst()
    await host.load_sequence(
        [isa.insn_pull(0), isa.insn_out(isa.OUT_RESERVED, 1), isa.NOP]
    )
    await host.transact(isa.CMD_PUSH_TX, 0, 0x8000)
    await host.start()
    await host.clocks(8)
    await host.halt()
    assert int(dut.uio_out.value) & 1

    await host.pulse_rst()
    await host.load_sequence([isa.insn_in(isa.IN_UIO0, 17)])
    host.uio_in = 0
    host.set_run(1)
    reached = False
    for _ in range(24):
        await host.step()
        if _pc(dut) == 1:
            reached = True
            break
    await host.halt()
    assert reached


@cocotb.test()
async def test_push_if_clr_full_and_pull_edges(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.insn_push(if_full=1, clr=1), isa.NOP])
    await host.start()
    await host.clocks(6)
    await host.halt()
    status = await host.status()
    assert status & (1 << isa.ST_RX_EMPTY)
    assert not (status & (1 << isa.ST_ERR))

    host.uio_in = 0x01
    await host.pulse_rst()
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_X, 3),
            isa.insn_in(isa.IN_UIO0, 1),
            isa.insn_push(0, 1),
            isa.insn_jmp(isa.JMP_DJNZ_X, 1),
            isa.NOP,
        ]
    )
    host.set_run(1)
    await host.clocks(24)
    await host.halt()
    status = await host.status()
    assert status & (1 << isa.ST_RX_FULL), hex(status)
    await host.halt()
    await host.load_imem([isa.insn_push(0, 0, delay=1)] * 32)
    await host.start()
    await host.clocks(10)
    await host.halt()
    status = await host.status()
    assert status & (1 << isa.ST_ERR), hex(status)
    assert status & (1 << isa.ST_RX_FULL)

    await host.transact(isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_CLR_ERR)
    await host.pulse_rst()
    await host.load_sequence([isa.insn_pull(0), isa.NOP])
    await host.start()
    await host.clocks(6)
    await host.halt()
    _, _, osr = await host.read_reg(isa.REG_OSR)
    assert osr == 0
    status = await host.status()
    assert status & (1 << isa.ST_ERR)

    await host.transact(isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_CLR_ERR)
    await host.pulse_rst()
    await host.load_sequence([isa.insn_pull(1, delay=2), isa.NOP])
    await host.start()
    await host.clocks(6)
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc == 0
    await host.transact(isa.CMD_PUSH_TX, 0, 0x4444)
    await host.clocks(6)
    await host.halt()
    _, _, osr = await host.read_reg(isa.REG_OSR)
    assert osr == 0x4444


@cocotb.test()
async def test_set_all_and_irq_clr_wins(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x15),
            isa.insn_set(isa.SET_OE_LO, 0x0A),
            isa.insn_set(isa.SET_OUT_HI, 0x05),
            isa.insn_set(isa.SET_OE_HI, 0x02),
            isa.insn_set(isa.SET_X, 9),
            isa.insn_set(isa.SET_Y, 11),
            isa.insn_set(isa.SET_JMP_PIN, 0x03),
            isa.insn_poke(2, 1),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(16)
    await host.halt()
    assert (int(dut.uio_oe.value) & 0x1F) == 0x0A
    assert ((int(dut.uio_oe.value) >> 5) & 0x7) == 0x2
    _, _, x = await host.read_reg(isa.REG_X)
    _, _, y = await host.read_reg(isa.REG_Y)
    assert x == 9
    assert y == 11

    await host.transact(isa.CMD_WRITE_X, 0, 0xBEEF)
    await host.transact(isa.CMD_WRITE_Y, 0, 0xCAFE)
    _, _, x = await host.read_reg(isa.REG_X)
    _, _, y = await host.read_reg(isa.REG_Y)
    assert x == 0xBEEF
    assert y == 0xCAFE

    await host.load_sequence(
        [
            isa.insn_irq(clr=1, set_=1, idx=isa.IRQ_SOFT),
            isa.insn_irq(idx=isa.IRQ_RESERVED_MIN),
            isa.insn_irq(set_=1, idx=isa.IRQ_SOFT),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(12)
    await host.halt()
    status = await host.status()
    assert status & (1 << isa.ST_IRQ)


@cocotb.test()
async def test_nop_wrap_status_still_works(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.NOP] * 32)
    await host.start()
    await host.clocks(40)
    status = await host.status()
    assert status & (1 << isa.ST_RUNNING)
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc <= 31

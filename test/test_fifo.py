# SPDX-License-Identifier: Apache-2.0
"""cocotb TX/RX FIFO tests. Not in CI until RTL replaces the echo stub."""

import cocotb

from host import boot_dut
from sim import isa


@cocotb.test()
async def test_reset_fifos_empty(dut):
    host = await boot_dut(dut)
    status = await host.status()
    assert status & (1 << isa.ST_TX_EMPTY)
    assert status & (1 << isa.ST_RX_EMPTY)
    assert not (status & (1 << isa.ST_TX_FULL))
    assert not (status & (1 << isa.ST_RX_FULL))


@cocotb.test()
async def test_tx_fill_full_and_order(dut):
    host = await boot_dut(dut)
    words = [0x1111, 0x2222, 0x3333, 0x4444]
    for w in words:
        code, _, _ = await host.transact(isa.CMD_PUSH_TX, 0, w)
        assert code == isa.CMD_PUSH_TX
    status = await host.status()
    assert status & (1 << isa.ST_TX_FULL)
    await host.load_sequence(
        [
            isa.insn_pull(0),
            isa.insn_pull(0),
            isa.insn_pull(0),
            isa.insn_pull(0),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(10)
    await host.halt()
    code, _, osr = await host.read_reg(isa.REG_OSR)
    assert code == isa.CMD_READ_REG
    assert osr == words[-1]
    status = await host.status()
    assert status & (1 << isa.ST_TX_EMPTY)


@cocotb.test()
async def test_pop_rx_after_core_push(dut):
    host = await boot_dut(dut)
    host.uio_in = 0x01
    await host.load_sequence(
        [
            isa.insn_in(isa.IN_UIO0, 1),
            isa.insn_push(0, 0),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(8)
    await host.halt()
    code, _, data = await host.transact(isa.CMD_POP_RX)
    assert code == isa.CMD_POP_RX
    assert data & 1 == 1
    code, _, data = await host.transact(isa.CMD_POP_RX)
    assert code == isa.RESP_ERR


@cocotb.test()
async def test_block_pull_unblocked_by_host(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.insn_pull(1), isa.NOP])
    await host.start()
    await host.clocks(8)
    assert (int(dut.uo_out.value) >> 2) & 1 == 1
    code, _, pc = await host.read_reg(isa.REG_PC)
    assert pc == 0
    await host.transact(isa.CMD_PUSH_TX, 0, 0xBEEF)
    await host.clocks(4)
    await host.halt()
    code, _, osr = await host.read_reg(isa.REG_OSR)
    assert osr == 0xBEEF


@cocotb.test()
async def test_host_push_and_core_pull_same_window(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.insn_pull(1), isa.NOP])
    await host.start()
    await host.clocks(6)
    await host.transact(isa.CMD_PUSH_TX, 0, 0x7777)
    await host.clocks(4)
    await host.halt()
    _, _, osr = await host.read_reg(isa.REG_OSR)
    assert osr == 0x7777
    status = await host.status()
    assert status & (1 << isa.ST_TX_EMPTY)


@cocotb.test()
async def test_fifo_irq_en_raises_sticky(dut):
    host = await boot_dut(dut)
    await host.transact(isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_FIFO_IRQ_EN)
    host.uio_in = 0x01
    await host.load_sequence(
        [
            isa.insn_in(isa.IN_UIO0, 1),
            isa.insn_push(0, 0),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(8)
    status = await host.status()
    assert status & (1 << isa.ST_IRQ)
    assert not (status & (1 << isa.ST_RX_EMPTY))


@cocotb.test()
async def test_irq_clear_only_selected_fifo(dut):
    host = await boot_dut(dut)
    await host.transact(isa.CMD_PUSH_TX, 0, 1)
    host.uio_in = 0x01
    await host.load_sequence(
        [
            isa.insn_in(isa.IN_UIO0, 1),
            isa.insn_push(0, 0),
            isa.insn_irq(clr=1, idx=isa.IRQ_CLR_RX),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(10)
    await host.halt()
    status = await host.status()
    assert status & (1 << isa.ST_RX_EMPTY)
    assert not (status & (1 << isa.ST_TX_EMPTY))


@cocotb.test()
async def test_fifo_pointer_wrap_eight(dut):
    host = await boot_dut(dut)
    pulled = []
    for i in range(8):
        if i:
            await host.pulse_rst()
        code, _, _ = await host.transact(isa.CMD_PUSH_TX, 0, 0x0100 + i)
        assert code == isa.CMD_PUSH_TX
        await host.load_sequence(
            [isa.insn_pull(0), isa.insn_jmp(isa.JMP_ALWAYS, 1)]
        )
        await host.start()
        await host.clocks(6)
        await host.halt()
        _, _, osr = await host.read_reg(isa.REG_OSR)
        pulled.append(osr)
    assert pulled == [0x0100 + i for i in range(8)]


@cocotb.test()
async def test_core_push_and_host_pop_overlap(dut):
    host = await boot_dut(dut)
    host.uio_in = 0x01
    await host.load_sequence(
        [
            isa.insn_in(isa.IN_UIO0, 1),
            isa.insn_push(0, 1),
            isa.insn_jmp(isa.JMP_ALWAYS, 0),
        ]
    )
    await host.start()
    words = []
    for _ in range(6):
        await host.clocks(8)
        status = await host.status()
        if not (status & (1 << isa.ST_RX_EMPTY)):
            code, _, data = await host.transact(isa.CMD_POP_RX)
            if code == isa.CMD_POP_RX:
                words.append(data & 1)
    await host.halt()
    assert len(words) >= 2
    assert all(bit == 1 for bit in words)

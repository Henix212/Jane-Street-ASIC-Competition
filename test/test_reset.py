# SPDX-License-Identifier: Apache-2.0
"""cocotb reset / pad / PINMODE tests. Not in CI until RTL replaces the echo stub."""

import cocotb

from host import SYNC_CYCLES, boot_dut
from sim import isa


@cocotb.test()
async def test_hard_reset_pads(dut):
    host = await boot_dut(dut)
    assert int(dut.uio_oe.value) == 0
    assert int(dut.uio_out.value) == 0
    assert (int(dut.uo_out.value) >> 2) & 1 == 0  # BUSY
    assert (int(dut.uo_out.value) >> 3) & 1 == 0  # ERR
    status = await host.status()
    assert status & 0x05 == 0x05  # TX empty + RX empty


@cocotb.test()
async def test_core_run_visible_after_2ff(dut):
    host = await boot_dut(dut)
    host.set_run(1)
    await host.step()
    assert (int(dut.uo_out.value) >> 2) & 1 == 0
    await host.step()
    assert (int(dut.uo_out.value) >> 2) & 1 == 1
    host.set_run(0)
    await host.settle()
    assert (int(dut.uo_out.value) >> 2) & 1 == 0


@cocotb.test()
async def test_open_drain_clamps_pad_data(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x1F),
            isa.insn_set(isa.SET_OE_LO, 0x1F),
            isa.NOP,
        ],
        pinmode=0x01,
    )
    await host.start()
    await host.clocks(8)
    assert (int(dut.uio_out.value) & 1) == 0
    assert (int(dut.uio_oe.value) & 1) == 1


@cocotb.test()
async def test_oe_independent_of_data(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x1F),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(6)
    assert int(dut.uio_oe.value) == 0


@cocotb.test()
async def test_ena_low_clears_outputs(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x1F),
            isa.insn_set(isa.SET_OE_LO, 0x1F),
        ]
    )
    await host.start()
    await host.clocks(6)
    await host.clocks(2, ena=0, check=False)
    assert int(dut.uo_out.value) == 0
    assert int(dut.uio_oe.value) == 0
    assert int(dut.uio_out.value) == 0


@cocotb.test()
async def test_halt_holds_pin_shadows(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x01),
            isa.insn_set(isa.SET_OE_LO, 0x01),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(6)
    oe = int(dut.uio_oe.value)
    out = int(dut.uio_out.value)
    await host.halt()
    await host.clocks(4)
    assert int(dut.uio_oe.value) == oe
    assert int(dut.uio_out.value) == out


@cocotb.test()
async def test_irq_out_gated_status_pregate(dut):
    host = await boot_dut(dut)
    await host.transact(isa.CMD_WRITE_CTRL, 0, 0)
    await host.load_sequence(
        [
            isa.insn_irq(set_=1, idx=isa.IRQ_SOFT),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(6)
    assert (int(dut.uo_out.value) >> 1) & 1 == 0
    status = await host.status()
    assert status & (1 << isa.ST_IRQ)
    await host.halt()
    await host.transact(isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_IRQ_EN)
    await host.settle(SYNC_CYCLES)
    assert (int(dut.uo_out.value) >> 1) & 1 == 1


@cocotb.test()
async def test_soft_reset_preserves_imem(dut):
    host = await boot_dut(dut)
    words = [isa.insn_set(isa.SET_X, 3)]
    await host.load_sequence(words, clk_div=5)
    code, _, _ = await host.transact(isa.CMD_SOFT_RESET, 0, isa.SOFT_RESET_MAGIC)
    assert code == isa.CMD_SOFT_RESET
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    code, _, data = await host.transact(isa.CMD_READ_IMEM)
    assert code == isa.CMD_READ_IMEM
    assert data == words[0]
    code, _, data = await host.transact(isa.CMD_READ_REG, isa.REG_CLK_DIV)
    assert data == 5

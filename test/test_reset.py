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


@cocotb.test()
async def test_soft_reset_wrong_magic_sets_err(dut):
    host = await boot_dut(dut)
    words = [isa.insn_set(isa.SET_X, 3)]
    await host.load_sequence(words)
    code, _, data = await host.transact(isa.CMD_SOFT_RESET, 0, 0x0000)
    assert code == isa.RESP_ERR
    assert data & (1 << isa.ST_ERR)
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    code, _, data = await host.transact(isa.CMD_READ_IMEM)
    assert data == words[0]
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc == 0


@cocotb.test()
async def test_soft_reset_while_running_hiz(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x1F),
            isa.insn_set(isa.SET_OE_LO, 0x1F),
            isa.insn_jmp(isa.JMP_ALWAYS, 2),
        ]
    )
    await host.start()
    await host.clocks(8)
    assert int(dut.uio_oe.value) != 0
    await host.halt()
    code, _, _ = await host.transact(isa.CMD_SOFT_RESET, 0, isa.SOFT_RESET_MAGIC)
    assert code == isa.CMD_SOFT_RESET
    assert int(dut.uio_oe.value) == 0
    assert int(dut.uio_out.value) == 0
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc == 0
    await host.start()
    await host.clocks(8)
    await host.transact(isa.CMD_SOFT_RESET, 0, isa.SOFT_RESET_MAGIC)
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc <= 4
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    _, _, word = await host.transact(isa.CMD_READ_IMEM)
    assert word == isa.insn_set(isa.SET_OUT_LO, 0x1F)


@cocotb.test()
async def test_push_pull_drives_0_and_1(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OE_LO, 0x1F),
            isa.insn_set(isa.SET_OUT_LO, 0x15),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(8)
    assert (int(dut.uio_oe.value) & 0x1F) == 0x1F
    assert (int(dut.uio_out.value) & 0x1F) == 0x15
    await host.halt()
    await host.transact(isa.CMD_SOFT_RESET, 0, isa.SOFT_RESET_MAGIC)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OE_LO, 0x1F),
            isa.insn_set(isa.SET_OUT_LO, 0x00),
            isa.NOP,
        ]
    )
    await host.start()
    await host.clocks(8)
    assert (int(dut.uio_oe.value) & 0x1F) == 0x1F
    assert (int(dut.uio_out.value) & 0x1F) == 0


@cocotb.test()
async def test_od_pad_equation_all_bits(dut):
    host = await boot_dut(dut)
    await host.load_sequence(
        [
            isa.insn_set(isa.SET_OE_LO, 0x1F),
            isa.insn_set(isa.SET_OE_HI, 0x07),
            isa.insn_set(isa.SET_OUT_LO, 0x1F),
            isa.insn_set(isa.SET_OUT_HI, 0x07),
            isa.NOP,
        ],
        pinmode=0xA5,
    )
    await host.start()
    await host.clocks(10)
    uio_out = int(dut.uio_out.value)
    assert uio_out & 0xA5 == 0
    assert uio_out & 0x5A == 0x5A


@cocotb.test()
async def test_reset_during_wait_pull_shift_spi(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.insn_wait(1, isa.WAIT_PIN_PROTO0), isa.NOP])
    await host.start()
    await host.clocks(8)
    await host.pulse_rst()
    assert int(dut.uio_oe.value) == 0
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc == 0

    await host.load_sequence([isa.insn_pull(1), isa.NOP])
    await host.start()
    await host.clocks(8)
    await host.pulse_rst()
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc == 0

    await host.load_sequence([isa.insn_in(isa.IN_UIO0, 8), isa.NOP])
    await host.start()
    await host.clocks(4)
    await host.pulse_rst()
    _, _, pc = await host.read_reg(isa.REG_PC)
    assert pc == 0

    host.cs_n = 0
    host.spi_clk = 0
    await host.settle()
    host.spi_clk = 1
    await host.clocks(2)
    await host.pulse_rst()
    status = await host.status()
    assert status & 0x05 == 0x05


@cocotb.test()
async def test_bank_sel_unused(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.NOP, isa.NOP, isa.NOP])
    host.bank_sel = 0
    await host.start()
    await host.clocks(4)
    _, _, pc0 = await host.read_reg(isa.REG_PC)
    host.bank_sel = 3
    await host.clocks(4)
    _, _, x = await host.read_reg(isa.REG_X)
    _, _, y = await host.read_reg(isa.REG_Y)
    assert x == 0
    assert y == 0
    _, _, pc1 = await host.read_reg(isa.REG_PC)
    assert (pc1 & 0x1F) != (pc0 & 0x1F)

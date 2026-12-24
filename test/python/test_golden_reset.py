# SPDX-License-Identifier: Apache-2.0
"""Golden-model reset, power-down, and 2-FF sync. SPEC §3.1 / §5.7."""

from sim import isa


def test_hard_reset_known_state(host):
    snap = host.model.snapshot()
    assert snap["pc"] == 0
    assert snap["x"] == 0
    assert snap["y"] == 0
    assert snap["osr"] == 0
    assert snap["isr"] == 0
    assert snap["clk_div"] == 0
    assert snap["imem_ptr"] == 0
    assert snap["ctrl"] == 0
    assert snap["pinmode"] == 0
    assert snap["osr_empty"] == 1
    assert snap["isr_full"] == 0
    assert snap["tx_count"] == 0
    assert snap["rx_count"] == 0
    assert snap["irq_sticky"] == 0
    assert snap["err_flag"] == 0
    assert snap["uio_oe"] == 0
    assert snap["uio_out"] == 0
    assert snap["status"] == 0x05  # TX empty + RX empty
    assert ((snap["uo_out"] >> 2) & 1) == 0  # BUSY
    assert ((snap["uo_out"] >> 3) & 1) == 0  # ERR


def test_reset_does_not_clear_imem(host):
    host.model.imem[0] = 0xBEEF
    host.model.reset(0)
    host.clocks(2)
    host.model.reset(1)
    host.settle()
    assert host.model.imem[0] == 0xBEEF
    assert host.model.pc == 0


def test_power_down_clears_imem(host):
    host.model.imem[3] = 0xA5A5
    host.power_down()
    assert host.model.imem[3] == 0
    assert host.model.snapshot()["status"] == 0x05


def test_ena_low_is_power_down(host):
    host.model.imem[1] = 0x1111
    host.model.clk_div = 9
    host.step(ena=0)
    assert host.model.imem[1] == 0
    assert host.model.clk_div == 0
    assert host.model.uo_out == 0
    assert host.model.uio_oe == 0


def test_core_run_visible_only_after_2ff(host):
    host.set_run(1)
    host.step()
    assert host.model._core_run() == 0
    assert (host.model.status() & (1 << isa.ST_RUNNING)) == 0
    host.step()
    assert host.model._core_run() == 1
    assert host.model.status() & (1 << isa.ST_BUSY)
    assert host.model.status() & (1 << isa.ST_RUNNING)
    assert (host.model.uo_out >> 2) & 1


def test_soft_reset_preserves_imem_and_clk_div(host):
    host.model.imem[0] = 0xCAFE
    host.transact(isa.CMD_WRITE_CLK_DIV, 0, 7)
    host.transact(isa.CMD_WRITE_PINMODE, 0, 0x03)
    host.model.pc = 4
    code, _, _ = host.transact(isa.CMD_SOFT_RESET, 0, isa.SOFT_RESET_MAGIC)
    assert code == isa.CMD_SOFT_RESET
    assert host.model.imem[0] == 0xCAFE
    assert host.model.clk_div == 7
    assert host.model.pc == 0
    assert host.model.pinmode == 0
    assert host.model.uio_oe_shadow == 0
    host.settle()
    assert host.model.uio_oe == 0


def test_soft_reset_wrong_magic_sets_err(host):
    host.model.imem[0] = 0xCAFE
    host.model.pc = 3
    code, _, data = host.transact(isa.CMD_SOFT_RESET, 0, 0x0000)
    assert code == isa.RESP_ERR
    assert host.model.err_flag == 1
    assert host.model.imem[0] == 0xCAFE
    assert host.model.pc == 3
    assert data & (1 << isa.ST_ERR)


def test_bank_sel_does_not_change_isa_state(host):
    host.load_imem_direct([isa.NOP])
    host.bank_sel = 0
    host.start()
    host.clocks(4)
    pc = host.model.pc
    host.bank_sel = 3
    host.clocks(4)
    assert host.model.x == 0
    assert host.model.y == 0
    assert host.model.pc != pc or host.model.seq_phase == "fetch"

# SPDX-License-Identifier: Apache-2.0
"""Golden-model pads, PINMODE, OE, IRQ. SPEC §2 / §5.6."""

from sim import isa


def _apply_pads(host):
    host.model.rst_n = 1
    host.model._pads()


def test_open_drain_forces_pad_data_zero(host):
    host.model.uio_out_shadow = 0xFF
    host.model.uio_oe_shadow = 0xFF
    host.model.pinmode = 0x01
    _apply_pads(host)
    assert host.model.uio_out == 0xFE
    assert host.model.uio_oe == 0xFF


def test_push_pull_drives_shadow_when_oe_set(host):
    host.model.uio_out_shadow = 0xA5
    host.model.uio_oe_shadow = 0xFF
    host.model.pinmode = 0x00
    _apply_pads(host)
    assert host.model.uio_out == 0xA5
    assert host.model.uio_oe == 0xFF


def test_oe_independent_of_data(host):
    host.load_imem_direct(
        [
            isa.insn_set(isa.SET_OUT_LO, 0x1F),
            isa.NOP,
        ]
    )
    host.start()
    host.clocks(4)
    assert host.model.uio_out_shadow & 0x1F == 0x1F
    assert host.model.uio_oe == 0
    # High-Z: OE is 0, so the driven pad value is not enabled.


def test_irq_out_gated_but_status_sees_sticky(host):
    host.model.irq_sticky = 1
    host.model.ctrl = 0
    host.model.ui_sync2 = 0
    _apply_pads(host)
    assert (host.model.uo_out >> 1) & 1 == 0
    assert host.model.status() & (1 << isa.ST_IRQ)

    host.model.ctrl = 1 << isa.CTRL_IRQ_EN
    _apply_pads(host)
    assert (host.model.uo_out >> 1) & 1 == 1


def test_debug_state_is_pc_low_nibble(host):
    host.model.pc = 0x1A
    host.model.ui_sync2 = 0
    _apply_pads(host)
    assert (host.model.uo_out >> 4) & 0xF == 0xA


def test_busy_follows_synchronized_core_run(host):
    host.set_run(1)
    host.step()
    assert ((host.model.uo_out >> 2) & 1) == 0
    host.step()
    assert ((host.model.uo_out >> 2) & 1) == 1
    host.set_run(0)
    host.settle()
    assert ((host.model.uo_out >> 2) & 1) == 0

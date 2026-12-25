# SPDX-License-Identifier: Apache-2.0
"""Tiny Tapeout harness smoke. Default CI uses test_reset and friends."""

import cocotb

from host import boot_dut
from sim import isa


@cocotb.test()
async def test_project(dut):
    host = await boot_dut(dut)
    assert int(dut.uio_oe.value) == 0
    assert int(dut.uio_out.value) == 0
    assert (int(dut.uo_out.value) >> 2) & 1 == 0
    status = await host.status()
    assert status & (1 << isa.ST_TX_EMPTY)
    assert status & (1 << isa.ST_RX_EMPTY)

# SPDX-License-Identifier: Apache-2.0
"""Protocol reload and power-down recovery. SPEC §3.5."""

import cocotb

from host import boot_dut
from prog import load_program, uart_tx_word
from sim import isa


@cocotb.test()
async def test_reload_uart_then_blink(dut):
    host = await boot_dut(dut)
    uart, meta, n = load_program("uart_8n1.asm")
    assert n <= 32
    await host.load_sequence(uart, clk_div=49, pinmode=0)
    await host.transact(isa.CMD_PUSH_TX, 0, uart_tx_word(0x55))
    await host.start()
    saw_start = False
    for _ in range(4000):
        await host.step()
        if (int(dut.uio_oe.value) & 1) and (int(dut.uio_out.value) & 1) == 0:
            saw_start = True
            break
    assert saw_start
    await host.halt()

    await host.pulse_rst()
    blink, bmeta, bn = load_program("blink_custom.asm")
    assert bn <= 32
    await host.load_sequence(blink, clk_div=bmeta["clk_div"], pinmode=0)
    await host.start()
    seen = set()
    for _ in range(8000):
        await host.step()
        if int(dut.uio_oe.value) == 0xFF:
            seen.add(int(dut.uio_out.value) & 0xFF)
        if 0x15 in seen and 0xAA in seen:
            break
    await host.halt()
    assert 0x15 in seen or 0x55 in seen
    assert 0xAA in seen or 0x2A in seen


@cocotb.test()
async def test_power_down_requires_full_reload(dut):
    host = await boot_dut(dut)
    blink, meta, _ = load_program("blink_custom.asm")
    await host.load_sequence(blink, clk_div=meta["clk_div"], pinmode=0)
    await host.start()
    await host.clocks(40)
    await host.halt()

    # Deselect / power-down: ena=0 wipes IMEM and state.
    host.run = 0
    await host.clocks(8, ena=0, check=False)
    host.model.power_down()
    host.dut.ena.value = 1
    await host.reset()
    status = await host.status()
    assert status & (1 << isa.ST_TX_EMPTY)
    assert int(dut.uio_oe.value) == 0

    await host.load_sequence(blink, clk_div=meta["clk_div"], pinmode=0)
    await host.start()
    await host.clocks(80)
    assert int(dut.uio_oe.value) == 0xFF
    await host.halt()

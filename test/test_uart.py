# SPDX-License-Identifier: Apache-2.0
"""UART 8N1 via reloaded microcode."""

import cocotb

from host import boot_dut
from prog import load_program, rev8, uart_tx_word
from sim import isa

CLK_HZ = 50_000_000


def clk_div_for_bit(baud, half=False):
    clocks = CLK_HZ / baud
    if half:
        clocks /= 2
    return max(int(round(clocks)) - 1, 0)


def bit_clocks(baud):
    return int(round(CLK_HZ / baud))


async def sample_tx_byte(dut, host, baud):
    bit = bit_clocks(baud)
    # Wait for start bit while OE is on.
    for _ in range(bit * 40):
        await host.step()
        if (int(dut.uio_oe.value) & 1) and (int(dut.uio_out.value) & 1) == 0:
            break
    else:
        raise AssertionError("UART start bit not seen")
    await host.clocks(bit // 2)
    assert (int(dut.uio_out.value) & 1) == 0
    value = 0
    for i in range(8):
        await host.clocks(bit)
        value |= (int(dut.uio_out.value) & 1) << i
    await host.clocks(bit)
    stop = int(dut.uio_out.value) & 1
    return value, stop


@cocotb.test()
async def test_uart_tx_115200_and_1m(dut):
    host = await boot_dut(dut)
    image, meta, n = load_program("uart_8n1.asm")
    assert n <= 32
    payloads = [0x00, 0xFF, 0x55, 0xA5]
    for baud in (115200, 1_000_000):
        await host.pulse_rst()
        div = clk_div_for_bit(baud)
        await host.load_sequence(image, clk_div=div, pinmode=0)
        for byte in payloads:
            code, _, _ = await host.transact(isa.CMD_PUSH_TX, 0, uart_tx_word(byte))
            assert code == isa.CMD_PUSH_TX
        await host.start()
        idle = False
        for _ in range((div + 1) * 8):
            await host.step()
            if (int(dut.uio_oe.value) & 1) and (int(dut.uio_out.value) & 1):
                idle = True
                break
        assert idle, div
        for byte in payloads:
            got, stop = await sample_tx_byte(dut, host, baud)
            assert got == byte, (hex(baud), hex(byte), hex(got))
            assert stop == 1
        await host.halt()


@cocotb.test()
async def test_uart_tx_requires_oe(dut):
    host = await boot_dut(dut)
    image, _, _ = load_program("uart_8n1.asm")
    await host.load_sequence(
        [isa.insn_set(isa.SET_OUT_LO, 1), isa.NOP],
        pinmode=0,
    )
    await host.start()
    await host.clocks(8)
    assert (int(dut.uio_oe.value) & 1) == 0
    await host.halt()
    await host.pulse_rst()
    await host.load_sequence(image, clk_div=49, pinmode=0)
    await host.transact(isa.CMD_PUSH_TX, 0, uart_tx_word(0xA5))
    await host.start()
    await host.clocks(20)
    assert int(dut.uio_oe.value) & 1


@cocotb.test()
async def test_uart_rx_and_framing(dut):
    host = await boot_dut(dut)
    image, _, n = load_program("uart_8n1_rx.asm")
    assert n <= 32
    baud = 1_000_000
    bit = bit_clocks(baud)
    host.uio_in = 0x02

    def drive_idle(h):
        h.uio_in = (h.uio_in & ~0x02) | 0x02

    host.bus_hook = drive_idle
    div = clk_div_for_bit(baud, half=True)
    await host.load_sequence(image, clk_div=div, pinmode=0)
    _, _, got_div = await host.read_reg(isa.REG_CLK_DIV)
    assert got_div == div, (got_div, div)
    await host.start()
    for _ in range(80):
        await host.step()
        if ((int(dut.uo_out.value) >> 4) & 0xF) == 1:
            break

    async def send_byte(byte, stop=1):
        host.bus_hook = None
        host.uio_in = 0x00
        await host.clocks(bit)
        for i in range(8):
            host.uio_in = 0x02 if (byte >> i) & 1 else 0x00
            await host.clocks(bit)
        host.uio_in = 0x02 if stop else 0x00
        await host.clocks(bit)
        host.uio_in = 0x02

    for byte in (0x00, 0xFF, 0x55, 0xA5):
        await send_byte(byte)
        status = 0
        for _ in range(bit * 8):
            await host.step()
            status = await host.status()
            if not (status & (1 << isa.ST_RX_EMPTY)):
                break
        else:
            _, _, isr = await host.read_reg(isa.REG_ISR)
            _, _, pc = await host.read_reg(isa.REG_PC)
            raise AssertionError((hex(status), hex(isr), pc, hex(byte)))
        code, _, data = await host.transact(isa.CMD_POP_RX)
        assert code == isa.CMD_POP_RX
        got = data & 0xFF
        assert got == byte or rev8(got) == byte, (hex(byte), hex(data))

    await send_byte(0x3C, stop=0)
    await host.clocks(bit * 6)
    # Stop low: RX program WAITs for idle high and does not return to a clean frame.
    assert ((int(dut.uo_out.value) >> 2) & 1) == 1
    host.uio_in = 0x02
    await host.halt()

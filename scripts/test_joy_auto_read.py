#!/usr/bin/env python3
"""Exercise linked controller mapping and serial reads with synthetic Joybus replies."""
import argparse

from linked_cpu_regression import CPU, load_elf


def check(elf):
    memory, sym = load_elf(elf)
    cpu = CPU(memory)

    def call(name, address=0, value=0):
        cpu.pattern()
        cpu.regs[4:6] = address, value
        assert cpu.execute(sym[name], max_steps=512) == 'return'
        return cpu.regs[2]

    def flush(control, expected):
        call('write_nmitimen', value=control)
        call('input_flush')
        for i, mask in enumerate(expected):
            low = call('read_joyxl', 0x4218 + 2 * i)
            high = call('read_joyxh', 0x4219 + 2 * i)
            assert (high << 8 | low) == mask, (i, high, low, mask)

    def strobe():
        call('write_joywr', value=1)
        call('write_joywr', value=0)

    def serial(port, first, end):
        for bit in range(first, end):
            actual = call(('read_joya', 'read_joyb')[port])
            if bit >= 16:
                expected = 3
            else:
                shift = 15 - bit
                primary = (pads[port] >> shift) & 1
                secondary = (pads[port + 2] >> shift) & 1
                expected = primary | (secondary << 1)
            assert actual == expected, (port, bit, actual, expected)

    # Each eight-byte response holds flags at +2 and N64 buttons at +4.
    for i, buttons in enumerate((0x8002, 0x4004, 0x0109, 0x0830)):
        base = sym['joybus_cmd'] + 8 * i
        cpu.write(base + 2, 4, 1)
        cpu.write(base + 4, buttons, 2)
    pads = (0x5000, 0xA000, 0x01C0, 0x0830)
    if 'remote_button_frames' in sym:
        cpu.write(sym['remote_button_frames'], 0)

    # NMI alone must preserve independent positions across a frame boundary.
    flush(0, pads)
    strobe()
    serial(0, 0, 3)
    serial(1, 0, 5)
    flush(0x80, pads)
    call('write_joywr', value=0)
    serial(0, 3, 18)
    serial(1, 5, 18)

    # Auto-read consumes both ports even with NMI disabled. A fresh strobe
    # recovers all four streams, including the two secondary data lines.
    for control in (1, 0x81):
        strobe()
        serial(1, 0, 2)
        flush(control, pads)
        for port in (0, 1):
            serial(port, 16, 19)
        strobe()
        for port in (0, 1):
            serial(port, 0, 18)

    # An error must clear stale button data without changing adjacent pads.
    cpu.write(sym['joybus_cmd'] + 10, 0x84, 1)
    pads = (pads[0], 0, pads[2], pads[3])
    flush(1, pads)
    strobe()
    serial(1, 0, 18)
    if 'remote_button_frames' in sym:
        cpu.write(sym['remote_buttons'], 0x1230)
        cpu.write(sym['remote_button_frames'], 1)
        strobe()
        flush(1, (0x1230, *pads[1:]))
        serial(0, 16, 18)
    print('Controller mapping, serial reads and auto-read passed:', elf)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf')
    check(parser.parse_args().elf)

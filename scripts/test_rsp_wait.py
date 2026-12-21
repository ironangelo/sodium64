#!/usr/bin/env python3
"""Check the linked wait for renderer HALT without modelling RCP timing."""
import sys
from linked_cpu_regression import CPU, load_elf


class Status(CPU):
    def read(self, address, size=4):
        if (address & 0x1fffffff) == 0x04040010:
            assert size == 4
            self.polls.append(self.steps)
            return 0x102 | int(len(self.polls) > self.busy)
        return super().read(address, size)


def test(elf):
    mem, s = load_elf(elf)
    for busy in (0, 1, 2, 7, 32, 64, 127):
        for queue in (0, 4):
            c = Status(mem)
            c.pattern()
            c.busy, c.polls = busy, []
            c.regs[13] = queue
            before = c.regs.copy()
            c.execute(s['rsp_wait'], stop=s['rsp_wait'] + 20, max_steps=20000)
            assert len(c.polls) == busy + 1 and c.polls[0] <= 2
            assert all(128 < b - a < 150 for a, b in zip(c.polls, c.polls[1:]))
            assert c.regs[14] == queue ^ 4 and not c.memory_writes
            assert all(r == before[i] for i, r in enumerate(c.regs) if i not in (8, 14))
    print('PASS immediate SP_STATUS check, bounded retries and queue ownership')


if __name__ == '__main__':
    test(sys.argv[1])

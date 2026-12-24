"""Decode the SPC700 dispatch word for the linked tests and Ares debugger."""


def jit_header(entry: int) -> int:
    if entry == 0 or entry & 0x80000000:
        return entry
    # Positive entries name the code, 12 bytes past the block tag fields.
    code = 0x801C0000 + ((entry & 0xFFFF) << 2)
    if code == 0x801C0000 or code & 31:
        raise ValueError(f"Invalid SPC700 dispatch word 0x{entry:08x}")
    return code - 12

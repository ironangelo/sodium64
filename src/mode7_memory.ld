/* Keep the executable, initialized data and BSS clear of the Mode 7 arrays. */
ASSERT(__bss_end <= 0x800B5200, "Image overlaps fixed Mode 7 row records")

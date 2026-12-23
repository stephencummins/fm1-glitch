/* SPDX-License-Identifier: GPL-3.0-only */
/* the SDK library's CRC-32 (reflected, no final inversion), for the host */
#include <stdint.h>
uint32_t groove_crc32(uint32_t crc, const uint8_t *p, unsigned n)
{
    while (n--) { crc ^= *p++; for (int i = 0; i < 8; i++) crc = crc >> 1 ^ (crc & 1u ? 0xEDB88320u : 0u); }
    return crc;
}

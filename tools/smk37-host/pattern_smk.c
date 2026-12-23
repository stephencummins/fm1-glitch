/* SPDX-License-Identifier: GPL-3.0-only */
/* host check: GLITCH's patterns in the SMK-37 Elite's 0x29000 bytes of user flash (no hardware) */
#include "../../app/glitch.c"
#include <stdio.h>
#define USER 0x29000u
static uint8_t flash[USER + 4096], before[USER + 4096];   /* a guard sector after the end */
static unsigned bad_access, fails;
static int in(uint32_t off, size_t n) { if (off > USER || n > USER - off) { bad_access++; return 0; } return 1; }
uint32_t fm1_flash_size(void) { return USER; }
int fm1_flash_read(uint32_t off, void *dst, size_t n) { if (!in(off, n)) return -1; memcpy(dst, flash + off, n); return 0; }
int fm1_flash_write(uint32_t off, const void *src, size_t n)
{
    if (!in(off, n)) return -1;
    for (size_t i = 0; i < n; i++) flash[off + i] &= ((const uint8_t *)src)[i];   /* as NOR flash: only clears bits */
    return 0;
}
int fm1_flash_erase(uint32_t off) { if (off % 4096u || !in(off, 4096)) return -1; memset(flash + off, 0xFF, 4096); return 0; }
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL: " __VA_ARGS__); printf("\n"); } } while (0)
int main(void)
{
    static struct g_slot want[G_PATTERNS][G_SLOTS];
    static uint32_t seeds[G_PATTERNS];
    CHECK(GROOVE_FLASH_BYTES == USER, "map ends at %#x", (unsigned)GROOVE_FLASH_BYTES);
    CHECK(GROOVE_TUNING_OFFSET == 163840 && GROOVE_LIBRARY_OFFSET == 147456 && PATTERN_BASE == 81920,
          "map: tuning %u library %u patterns %u", (unsigned)GROOVE_TUNING_OFFSET, (unsigned)GROOVE_LIBRARY_OFFSET, (unsigned)PATTERN_BASE);
    for (unsigned i = 0; i < sizeof flash; i++) flash[i] = (uint8_t)(i * 31u + (i >> 12));   /* leftovers of another firmware */
    memcpy(before, flash, sizeof flash);
    for (unsigned n = 0; n < G_PATTERNS; n++) CHECK(!glitch_pattern_stored(n), "leftovers taken for pattern %u", n);
    for (unsigned pass = 0; pass < 2; pass++) {             /* twice: over leftovers, then over patterns */
        for (unsigned n = 0; n < G_PATTERNS; n++) {
            glitch_randomize(1000u * (pass + 1) + n);
            g_mutes = n * 3u; g_seed = 77u + n + pass;
            memcpy(want[n], g_live, sizeof want[n]); seeds[n] = g_seed;
            CHECK(glitch_save(n) == 0, "save %u", n);
        }
        for (unsigned n = 0; n < G_PATTERNS; n++) {
            memset(g_live, 0, sizeof g_live); g_mutes = 0;
            CHECK(glitch_pattern_stored(n), "pattern %u not stored", n);
            glitch_select_pattern(n);
            CHECK(!memcmp(want[n], g_live, sizeof want[n]) && g_mutes == n * 3u && g_seed == seeds[n], "pattern %u came back different", n);
        }
    }
    CHECK(glitch_save(G_PATTERNS) != 0, "pattern 17 accepted");
    CHECK(!memcmp(before, flash, PATTERN_BASE), "settings area changed");
    CHECK(!memcmp(before + GROOVE_LIBRARY_OFFSET, flash + GROOVE_LIBRARY_OFFSET, sizeof flash - GROOVE_LIBRARY_OFFSET), "library, tuning or guard changed");
    CHECK(!bad_access, "%u accesses out of range", bad_access);
    printf("pattern_smk: %s (record %u bytes)\n", fails ? "FAILED" : "all passed", (unsigned)sizeof(struct g_record));
    return fails != 0;
}

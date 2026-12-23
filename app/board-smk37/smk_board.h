/* SPDX-License-Identifier: GPL-3.0-only */
/* glitch-smk37: board constants: the board pack's, and the one GLITCH's storage map takes from it. */
#pragma once
/* The Elite's user flash is 0x29000 bytes (41 sectors); the FM-1's is 536,576. Settings keep the first 68 KiB and
 * this is the rest: GLITCH's 16 patterns, the DX7 banks and the tuning sector are counted back from its end.
 * Read by app/instrument.h. */
#define GROOVE_USER_SAMPLE_BYTES (0x29000 - 69632)

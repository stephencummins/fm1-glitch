/* SPDX-License-Identifier: GPL-3.0-only */
/* seq1-smk37: the SMK-37 Elite's keys, buttons and knobs behind the FM-1 board's names (fm1_in, fm1_input_init,
 * fm1_input_tick), from AISLING's hal/smk37/smk_input.h (smk37/). Its ids are the FM-1's matrix ids, in the order
 * M-VAVE's FM-1 scan (app/board/fm1_input.h) gives them: buttons 0..13, notes F3..G5 (27), encoders 0..6 (K2..K8),
 * plus 7 = K1 = MASTER, which panel.c turns into the FM-1's master potentiometer.
 * The scan interrupt runs while the SDK programs flash: its code and tables go to SRAM. */
#pragma once
#include <stdint.h>
#include <string.h>
#include "fm1.h"
#define SMK_ISR FM1_AUDIO_CODE
#define SMK_ISR_DATA FM1_AUDIO_DATA
#include "smk37/smk_input.h"

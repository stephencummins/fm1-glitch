/* SPDX-License-Identifier: GPL-3.0-only */
/* seq1-smk37: the SMK-37 Elite's ST7789V (240 x 240, no offset) on SPI1 group A: CLK PB6, DO PB7, D/C PB5, CS PC8,
 * from AISLING's hal/smk37/smk_lcd_hw.h (smk37/), plus the two calls the SDK board's lcd.inc also uses. */
#pragma once
#include "smk37/smk_lcd_hw.h"

static inline unsigned fm1_lcd_ready(void) { return (SMK_LCD_SPI_CON & 0x8000u) != 0; }
static void fm1_lcd_recover(void)                 /* as app/board/fm1_lcd_hw.h's, on the SMK's CS */
{
    SMK_LCD_SPI_CON = 0;
    __asm__ volatile("csync" ::: "memory");
    SMK_LCD_SPI_CNT = 0;
    fm1_lcd_deselect();
    SMK_LCD_SPI_CON = 0x4021u;
    ++fm1_lcd_timeouts;
}

/* SPDX-License-Identifier: GPL-3.0-only WITH GPL-3.0-linking-exception */
/* seq1-smk37: board services on the SMK-37 Elite. The timers are the FM-1 board's (app/board/device.c: same chip):
 * TIMER4 a free-running 24 MHz timebase, TIMER5 the 10 kHz scan (one matrix column a tick, AISLING's rate).
 * ADC: no channel is registered with the SDK's scan. The SMK's three analog lines (the pads, the faders, the
 * battery) sit behind muxes whose address the panel scan steps, so panel.c reads them itself, between the SDK's
 * own conversions (smk37/smk_adc.h, SMK_ADC_SHARED). Never registered: the FM-1's PB1 (the SMK's charger status)
 * and PB6 (the SMK's screen clock). */
#include "fm1_device.h"
#define REG32(address) (*(volatile uint32_t *)(address))
static void (*input_scan)(void);
static FM1_AUDIO_CODE __attribute__((interrupt(""))) void fm1_panel_irq(void)
{
    REG32(0x10900U) |= 0x4000U;
    if (input_scan) input_scan();
}
__attribute__((minsize)) void fm1_device_start(void (*scan)(void))
{
    REG32(0x10800U) = 0;
    REG32(0x10808U) = 0xffffffffU;
    REG32(0x10804U) = 0;
    REG32(0x10800U) = 0x4009U;
    input_scan = scan;
    REG32(0x10900U) = 0x4000U;
    REG32(0x10904U) = 0;
    REG32(0x10908U) = 600U;
    fm1_device_irq_attach(63U, fm1_panel_irq, 5U);
    REG32(0x10900U) = 0x4019U;
}

/* SPDX-License-Identifier: GPL-3.0-only WITH GPL-3.0-linking-exception */
/* glitch-smk37 (from seq1-smk37): the fm1.h panel API (controls, LEDs, screen) on the M-VAVE SMK-37 Elite.
 * Replaces app/board/panel.c (M-VAVE's, for the FM-1) in an SMK build; app/board/audio.c is shared (same codec).
 *
 * What differs from the FM-1 board, and why:
 *   - TRS MIDI IN off: the SDK's UART RX pin is PH8, the SMK's button row 6 (fm1_io_trs_midi_enabled = 0).
 *   - No PB1/PB6 analog setup: on the SMK, PB1 is the charger's status (held low 8 s it resets the chip) and PB6 is
 *     the screen's SPI clock. The battery is mux C, address 7, on PA10: read with the pads (below).
 *   - MASTER is an encoder (K1) on the SMK, not a potentiometer: its detents drive a virtual 0..1023 knob, which
 *     GLITCH uses as the master volume: it starts at the middle and 32 detents cover the whole range.
 *   - LEDs: 0..13 light the SMK button doing that FM-1 button's job (AISLING's SMK_BTN_LED); the note keys
 *     (14..40) have no LEDs on the SMK. GLITCH's faint glow (fm1_led_dim) is the scan's dim level. SEQ PLAY has
 *     one light, not the FM-1's white and green: glow = stopped, full = running (fm1_led_play_green).
 *   - THE PADS ARE THE 16 WHITE KEYS OF THE FM-1's 27 (F3..G5), in order: the top row left to right the first
 *     eight, the bottom row the second eight. A pad down is its key down, and a pad's light is its key's LED. So
 *     wherever GLITCH uses the white keys as sixteen of something, the pads are that with lights: slots, steps,
 *     patterns and effects. The keys themselves still work as before.
 *     The table is GLITCH's g_white_key: another fm1_open firmware may want another.
 *     Reading them: smk37/smk_adc.h (AISLING's scan, changed to share the converter with the SDK's own scan).
 *     Lighting them: smk37/smk_rgb.h (AISLING's, unchanged), sent from fm1_controls_read when a light changed and
 *     no screen transfer is running (the lights and the screen share SPI1).
 *     Both ran on an Elite in seq1-smk37 (22 Dec 2026); in this firmware see SMK37.md.
 *   - The SMK's other controls (KNOB BANK, FADER BANK, <, >, the 10 outer keys, faders, wheels) are read by the
 *     scan but not offered: fm1.h has no place for them. */
#include "fm1.h"
#include "fm1_device.h"
#include "fm1_input.h"
#include "fm1_lcd_hw.h"
#include "lcd.inc"
#define SMK_ADC_SHARED 1
#include "smk37/smk_adc.h"
#include "smk37/smk_rgb.h"

#define SMK_KNOB_START 512    /* master volume: the middle */
#define SMK_KNOB_STEP 32      /* 32 detents end to end */
#define SMK_DIM_DIV 6u        /* a glowing button: lit on one tick in 6, as the FM-1's one frame in 6 */
#define SMK_BTN_PLAY 12U

#define SMK_LCD_BAUD 4u        /* lcd.inc's fm1_lcd_baud(4): what SPI1 goes back to after a frame of lights */
#define SMK_PAD_LIT 0x280E00u  /* a lit pad: orange, 40/64 (AISLING's brightness for a held pad) */
#define SMK_PAD_HELD 0x282828u /* a pad under a finger: white */

/* pad -> note key (bit of fm1_controls.keys; LED 14 + it): GLITCH's g_white_key */
static const uint8_t SMK_PAD_KEY[SMK_NPAD] = {0, 2, 4, 6, 7, 9, 11, 12, 14, 16, 18, 19, 21, 23, 24, 26};

static uint8_t controls_started;
static int32_t smk_knob = SMK_KNOB_START;
static uint32_t smk_lit, smk_dim;          /* buttons 0..13: full, glowing */
static uint8_t smk_play_running;
static uint32_t smk_key_lit;                /* the note keys' LEDs as GLITCH set them: bit = key 0..26 */
static uint32_t smk_pads_shown = ~0u;       /* what the pads' lights show: lit << 16 | held (~0: nothing sent yet) */

uint8_t fm1_io_trs_midi_enabled(void) { return 0U; }

/* the 10 kHz panel interrupt: the analog scan around the matrix scan, as AISLING's main_fm1.c runs them */
static SMK_ISR void smk_scan(void)
{
    smk_mux = (uint8_t)smk_an_pre();
    fm1_input_tick();
    smk_an_post();
}

/* the pads' lights, if they changed: control task only. The frame takes SPI1 for under a millisecond, so not while
 * a screen band is still going out: then it waits for the next pass (and asks for one). */
LCD_NI void smk_pads_show(uint32_t held)
{
    uint32_t lit = 0, want, i;
    for (i = 0; i < SMK_NPAD; i++)
        lit |= (smk_key_lit >> SMK_PAD_KEY[i] & 1u) << i;
    want = lit << 16 | held;
    if (want == smk_pads_shown) return;
    if (display_pending) {
        if (!fm1_lcd_ready()) { fm1_control_request(); return; }
        display_finish();
    }
    for (i = 0; i < SMK_NPAD; i++)
        smk_rgb_set(i, (held >> i & 1u) ? SMK_PAD_HELD : (lit >> i & 1u) ? SMK_PAD_LIT : 0u);
    smk_rgb_send(SMK_LCD_BAUD);
    smk_pads_shown = want;
}

LCD_FN void fm1_controls_init(void)
{
    if (!controls_started) {
        smk_pins_setup(SMK_OWN_ADC);      /* PA8, PC9, PA10: analog inputs, no pulls (the muxes' outputs) */
        fm1_input_init();
        smk_rgb_init();                   /* PC10 an output, low; the frame all dark */
        smk_an.batt = 1023u;              /* until the first scan has read it (a few ms): not "flat" */
        fm1_device_start(smk_scan);
        controls_started = 1U;
    }
}

LCD_FN void fm1_controls_read(struct fm1_controls *state)
{
    if (!state) return;
    struct fm1_controls snapshot;
    int32_t master;
    uint32_t pads, battery, i;
    uint32_t irq_state = fm1_device_irq_save();
    snapshot.keys = fm1_in.notes;
    snapshot.buttons = fm1_in.buttons;
    for (unsigned e = 0; e < 7U; ++e) {
        snapshot.encoders[e] = fm1_in.enc_steps[e];
        fm1_in.enc_steps[e] = 0;
    }
    master = fm1_in.enc_steps[SMK_ENC_MASTER];
    fm1_in.enc_steps[SMK_ENC_MASTER] = 0;
    pads = smk_an.pads;
    battery = smk_an.batt;
    fm1_device_irq_restore(irq_state);
    for (i = 0; i < SMK_NPAD; i++)
        if (pads >> i & 1u) snapshot.keys |= 1u << SMK_PAD_KEY[i];
    smk_knob += master * SMK_KNOB_STEP;
    if (smk_knob < 0) smk_knob = 0;
    if (smk_knob > 1023) smk_knob = 1023;
    snapshot.knob = (uint16_t)smk_knob;
    snapshot.battery = (uint16_t)(battery > 1023u ? 1023u : battery);
    *state = snapshot;
    smk_pads_show(pads);
}

LCD_FN static void smk_buttons_show(void)
{
    smk_leds(smk_lit | (uint32_t)smk_play_running << SMK_BTN_PLAY, smk_dim, SMK_DIM_DIV);
}

LCD_FN void fm1_led_set(unsigned key, int on)
{
    if (key >= 41U) return;
    if (key >= 14U) {                             /* a note key: no LED on the SMK; a white one shows on its pad */
        uint32_t k = 1U << (key - 14U);
        smk_key_lit = on ? (smk_key_lit | k) : (smk_key_lit & ~k);
        return;
    }
    uint32_t m = 1U << key;
    smk_lit = on ? (smk_lit | m) : (smk_lit & ~m);
    smk_buttons_show();
}

/* the FM-1's faint backlight under fm1_led_set: buttons only */
void fm1_led_dim(unsigned key, int on); /* app/glitch_screen.inc */
LCD_FN void fm1_led_dim(unsigned key, int on)
{
    if (key >= 14U) return;
    uint32_t m = 1U << key;
    smk_dim = on ? (smk_dim | m) : (smk_dim & ~m);
    smk_buttons_show();
}

/* the FM-1's green LED of PLAY: here SEQ PLAY's own light, full */
void fm1_led_play_green(int on); /* app/glitch_screen.inc */
LCD_FN void fm1_led_play_green(int on)
{
    smk_play_running = on != 0;
    smk_buttons_show();
}

/* host model: smk_adc.h's SMK_ADC_SHARED scan beside a model of the fm1_open SDK's adc_scan (from its disassembly:
 * every 2 ms; skips if CON bit 4 is set; CON = 0xF06E | ch << 8, |= 0x10, |= 0x40; ~200 us; its interrupt stores
 * RES and writes CON = 0x40, CON = 0). Checks: the SDK's conversions are never touched and its values never
 * polluted; every pad and fader is read with the right value; presses and releases are seen; the miss rate.
 * Variants: whether CON's bit 6 reads back, whether bit 4 clears itself when a conversion is done, and the SDK
 * caught half-way through starting (our interrupt landing between its writes, or between its look and its write). */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
static uint32_t r_con, r_res, r_wla, r_other;
#define SMK_REG(a) (*((a) == 0x13100u ? &r_con : (a) == 0x13104u ? &r_res : (a) == 0x11900u ? &r_wla : &r_other))
#define SMK_GPIO(p, r) r_other
#define SMK_IRQ_OFF() (irq_off++)
#define SMK_IRQ_ON() (irq_off--)
static int irq_off;
#define SMK_ADC_SHARED 1
#include "smk37/smk_adc.h"

static unsigned fails;
#define CHECK(c, ...) do { if (!(c)) { if (fails++ < 12) { printf("FAIL: " __VA_ARGS__); printf("\n"); } } } while (0)

static int v_bit6_reads, v_bit4_selfclear;         /* hardware variants */
static uint32_t pad_down;                           /* bit = pad */
static uint32_t analog(uint32_t ch, uint32_t addr)  /* what a channel reads at a mux address */
{
    if (ch == SMK_ADC_MUXA) return 100u + SMK_AN_LINE[addr] * 3u + ((pad_down >> SMK_AN_LINE[addr]) & 1u) * 200u;
    if (ch == SMK_ADC_MUXB) return 150u + SMK_AN_LINE[addr] * 3u + ((pad_down >> (8u + SMK_AN_LINE[addr])) & 1u) * 200u;
    if (ch == SMK_ADC_MUXC) return 600u + addr * 10u;
    return 0x155u;                                  /* the SDK's own channels (temperature...) */
}
/* the converter: a started conversion is done at the next tick edge (ours) or after 2 edges (the SDK's settings) */
static uint32_t conv_con, conv_left, conv_addr; static int conv_on;
static uint32_t mux_now;
static void hw_after_write(void)                    /* called wherever the model lets hardware notice CON */
{
    if ((r_con & 0x10u) && (r_con & 0x40u)) {       /* enabled + start: a conversion begins (or restarts) */
        if (!conv_on || (conv_con & 0xFF2Fu) != (r_con & 0xFF2Fu)) {
            conv_on = 1; conv_con = r_con; conv_addr = mux_now;
            conv_left = (r_con & 0xF000u) == 0xF000u ? 2u : 1u;
        }
        if (!v_bit6_reads) r_con &= ~0x40u;
        r_con &= ~0x80u;
    } else if (!(r_con & 0x10u) && !(r_con & 0xFF00u)) {
        conv_on = 0; r_con &= ~0x80u; if (!v_bit6_reads) r_con &= ~0x40u;
    }
}
/* the SDK */
static uint32_t sdk_expect_con, sdk_started, sdk_done, sdk_skipped, sdk_polluted, sdk_killed; static int sdk_on, sdk_stage;
static void sdk_write_rest(void) { r_con |= 0x10u; hw_after_write(); r_con |= 0x40u; hw_after_write(); sdk_expect_con = r_con; sdk_stage = 0; }
static void sdk_scan(int split)                     /* split 1: stop after the first write; 2: after the look */
{
    if (r_con & 0x10u) { sdk_skipped++; return; }
    if (split == 2) { sdk_stage = 2; return; }
    r_con = 0xF06Eu | 0xF00u; r_con &= ~0x10u;       /* channel 15, wait 15, interrupt enable, clear pending */
    r_con = 0xFF6Eu; hw_after_write();
    sdk_on = 1; sdk_started++;
    if (split == 1) { sdk_stage = 1; return; }
    sdk_write_rest();
}
static void sdk_resume(void)
{
    if (sdk_stage == 2) { r_con = 0xFF6Eu; hw_after_write(); sdk_on = 1; sdk_started++; sdk_write_rest(); }
    else if (sdk_stage == 1) sdk_write_rest();
}
static void tick_edge(void)                         /* 100 us pass */
{
    if (conv_on && conv_left && --conv_left == 0) {
        if ((r_con & 0xFF2Fu) != (conv_con & 0xFF2Fu)) { conv_on = 0; return; }   /* CON was rewritten: lost */
        r_res = analog((conv_con >> 8) & 0xFu, conv_addr);
        r_con |= 0x80u; if (v_bit4_selfclear) r_con &= ~0x10u;
        conv_on = 0;
        if ((conv_con & 0xF020u) == 0xF020u) {       /* the SDK's, with the interrupt enable: its handler runs */
            if (r_res != 0x155u) sdk_polluted++;
            r_con = 0x40u; hw_after_write(); r_con = 0; hw_after_write();
            sdk_on = 0; sdk_done++;
        }
    }
}
static uint32_t ticks;
static void our_tick(void)
{
    uint32_t before = r_con; int theirs = sdk_on && sdk_stage != 2;
    mux_now = smk_an_pre();                         /* (fm1_input_tick latches this address with its column) */
    hw_after_write();
    if (theirs && r_con != before) sdk_killed++;
    before = r_con;
    smk_an_post();
    hw_after_write();
    if (theirs && r_con != before) sdk_killed++;
    CHECK(irq_off == 0, "interrupts left off");
    ticks++;
}
static void run(uint32_t n, uint32_t *sdk_phase, uint32_t period, int splits)
{
    for (uint32_t i = 0; i < n; i++) {
        tick_edge();
        if (++*sdk_phase >= period) {
            *sdk_phase = 0;
            int split = splits ? (int)(rand() % 3) : 0;
            sdk_scan(split);
            if (split) { our_tick(); sdk_resume(); continue; }   /* our interrupt lands inside its start */
        }
        our_tick();
    }
}
int main(void)
{
    for (int var = 0; var < 8; var++) {
        v_bit6_reads = var & 1; v_bit4_selfclear = (var >> 1) & 1; int splits = (var >> 2) & 1;
        memset((void *)&smk_an, 0, sizeof smk_an); memset(&smk__an, 0, sizeof smk__an);
        r_con = r_res = 0; conv_on = 0; sdk_on = sdk_stage = 0; pad_down = 0; ticks = 0;
        sdk_started = sdk_done = sdk_skipped = sdk_polluted = sdk_killed = 0;
        uint32_t ph = 0; unsigned f0 = fails; srand(1 + var);
        for (uint32_t period = 19; period <= 21; period++) {        /* 2 ms, and a little off it: every phase */
            run(20000, &ph, period, splits);
            for (uint32_t m = 0; m < 3; m++) for (uint32_t a = 0; a < 8; a++)
                CHECK(smk_an.raw[m][a] == analog(SMK_AN_CH[m], a), "variant %d: mux %u address %u reads %u, not %u", var, m, a, smk_an.raw[m][a], analog(SMK_AN_CH[m], a));
            CHECK(smk_an.pads == 0, "variant %d: pads down at rest: %04x", var, smk_an.pads);
            for (uint32_t p = 0; p < 16; p++) {                      /* press and release every pad */
                pad_down = 1u << p; uint32_t t0 = ticks; uint32_t seen = 0;
                for (uint32_t k = 0; k < 400 && !seen; k++) { run(1, &ph, period, splits); if (smk_an.pads == (1u << p)) seen = ticks - t0; }
                CHECK(seen && seen <= 250, "variant %d: pad %u down seen after %u ticks (pads %04x)", var, p, seen, smk_an.pads);
                pad_down = 0; t0 = ticks; seen = 0;
                for (uint32_t k = 0; k < 400 && !seen; k++) { run(1, &ph, period, splits); if (smk_an.pads == 0) seen = ticks - t0; }
                CHECK(seen && seen <= 300, "variant %d: pad %u up seen after %u ticks", var, p, seen);
            }
        }
        CHECK(smk_an.batt == 670, "variant %d: battery %u", var, smk_an.batt);
        CHECK(sdk_polluted == 0 && sdk_killed == 0, "variant %d: SDK conversions polluted %u, touched %u", var, sdk_polluted, sdk_killed);
        CHECK(sdk_done + sdk_skipped >= sdk_started - 1 && sdk_done >= sdk_started - 1, "variant %d: SDK started %u, done %u", var, sdk_started, sdk_done);
        printf("variant %d (bit6 reads %d, bit4 self-clears %d, split starts %d): SDK %u done / %u skipped a turn; ours: %u scans, %u misses (%.1f%% of conversions)  %s\n",
               var, v_bit6_reads, v_bit4_selfclear, splits, sdk_done, sdk_skipped, smk_an.scans, smk_an.misses,
               100.0 * smk_an.misses / (smk_an.scans * 24.0 + 1), fails == f0 ? "ok" : "FAILED");
        CHECK(sdk_done * 2u >= sdk_done + sdk_skipped, "variant %d: the SDK got %u of %u turns", var, sdk_done, sdk_done + sdk_skipped);
    }
    /* the SDK's timer locked to ours (exactly 20 ticks), at every phase: it must still get its turns */
    for (int var = 0; var < 2; var++) for (uint32_t start = 0; start < 56; start++) {
        v_bit6_reads = 0; v_bit4_selfclear = var; uint32_t ph = 0;
        memset((void *)&smk_an, 0, sizeof smk_an); memset(&smk__an, 0, sizeof smk__an);
        r_con = r_res = 0; conv_on = 0; sdk_on = sdk_stage = 0; pad_down = 0; ticks = 0;
        sdk_started = sdk_done = sdk_skipped = sdk_polluted = sdk_killed = 0;
        for (uint32_t i = 0; i < start; i++) { tick_edge(); our_tick(); }
        run(20000, &ph, 20, 0);
        CHECK(sdk_done * 2u >= sdk_done + sdk_skipped, "locked, start %u, bit4 self-clears %d: the SDK got %u of %u turns", start, var, sdk_done, sdk_done + sdk_skipped);
        CHECK(sdk_polluted == 0 && sdk_killed == 0, "locked, start %u: SDK conversions polluted %u, touched %u", start, sdk_polluted, sdk_killed);
        for (uint32_t m = 0; m < 3; m++) for (uint32_t a = 0; a < 8; a++)
            CHECK(smk_an.raw[m][a] == analog(SMK_AN_CH[m], a), "locked, start %u: mux %u address %u reads %u", start, m, a, smk_an.raw[m][a]);
        if (start == 0 || start == 55) printf("locked at 20 ticks, start %u, bit4 self-clears %d: SDK %u done / %u skipped; ours %u misses in %u scans\n", start, var, sdk_done, sdk_skipped, smk_an.misses, smk_an.scans);
    }
    printf(fails ? "%u FAILED\n" : "all passed\n", fails);
    return fails != 0;
}

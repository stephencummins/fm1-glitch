# GLITCH on the M-VAVE SMK-37 Elite (an unofficial port, branch `smk37`)

A port of Thomas Treu's [GLITCH](https://github.com/ttreu/fm1-glitch) (from commit b4ad498) to the SMK-37 Elite.
GPL-3.0, as GLITCH. Not made, checked or supported by Thomas or M-VAVE.

**Status (2026-12-23): it runs on one Elite, and passed its hand tests there** ("Checked on an Elite", below).
Install it at your own risk.

**GLITCH's settings and patterns are kept at 0xC2000, where AISLING and SEQ-1 keep theirs, so they overwrite those.
It may save a setting by itself at the first start. Back up first.**

The board pack is `app/board-smk37/`; its `smk37/` files come from [AISLING](https://github.com/stephencummins/fm1-aisling)
(GPL-3.0-only; credits in `app/board-smk37/smk37/AISLING-LICENSING.md`). The build tools are in `tools/smk37/`.
The one change to GLITCH's own code is the size of the user area in `app/instrument.h`; an FM-1 build is
the same as before, byte for byte, except for its build id.

## What differs from the FM-1

- **Storage:** the Elite has 164 KiB of user flash, the FM-1 524 KiB. All 16 patterns fit. The space for the SDK's
  sample bank shrinks; GLITCH does not use it.
- **The pads are the 16 white keys**, with their lights: top row 1-8, bottom row 9-16. The keys still work too.
- **SEQ PLAY has one light:** faint = stopped, full = running (the FM-1's is white and green).
- **MASTER (K1) turns without end:** the volume starts at the middle, 32 clicks from silent to full.
- Not offered: the faders, wheels, KNOB/FADER BANK, < >, the 10 outer keys, MIDI over the TRS jack.

## Controls (GLITCH.md has the full list)

| GLITCH | on the Elite |
|---|---|
| OCT-, OCT+ | OCTAVE-, OCTAVE+ |
| FX, SEL, ENV, LFO | FX, SCALE, CHORD, NOTE REPEAT |
| EDIT, GLO, HOME, SAVE | PARA, GLOBE, PATCH, BT |
| ARP, SEQ, PLAY, REC | ARP, SEQ, SEQ PLAY, SEQ REC |
| MASTER, SELECT, PRESETS | K1, K2, K4 |
| K1-K4 | K5-K8 (KNOB 1-4) |

## Build

Needs Python 3, Docker, and JieLi's Linux toolchain (clang 4.0.1 pi32v2) in `~/.jieli/toolchain` or `--toolchain DIR`.

    python3 tools/smk37/fm1open_build.py . --board smk37 --ota tools/smk37/felucca-smk37-ota.bin --name glitch-smk37
    python3 tools/smk37/fwsc_check.py build/linux/glitch-smk37.fwsc

`felucca-smk37-ota.bin` is the update loader from AISLING 1.8.1's SMK-37 package (GPL-3.0-only; from Felucca by Leo
Kuroshita, Hügelton Instruments; source in `firmware/loader/` of the AISLING repo).
**Never put an FM-1 package of GLITCH on an Elite:** its user area covers the Elite's calibration data, which cannot
be recovered.

## Checked on a computer (2026-12-22; package sha256 f5340375...0728, 650,644 B)

- `fwsc_check.py`: USER [0xC2000, 0xEB000), no overlap with a protected range. AISLING's installer reads the package offline.
- `isr_sram_check.py` (panel scan): 14 functions, all in SRAM. GLITCH's 15 audio functions: all in SRAM, no reference to flash.
- Heap 113,388 B (GLITCH asks for at least 49,152). `fm1_io_trs_midi_enabled` returns 0.
- `tools/smk37-host/run.sh`: 16 patterns saved and read back twice, over leftovers of other data; settings, library,
  tuning and the sector after the end unchanged. The pad scan beside a model of the SDK's converter use.
- `tests/run_native.sh`: all passed.

## Checked on an Elite (2026-12-23, one unit, by hand)

Installed over SEQ-1, with AISLING's `fm1_install.py`: it restarted and reports `SMK-37 Elite_8730200`.

All of these worked: the screen and the faint button lights; the pads playing the slots; SEQ PLAY and its light; K1 as the
volume; adding, repeating and clearing steps with SEQ + pad; FX + pad effects; a new beat with ARP; saving a pattern
and loading it after a restart. It sounds good to its owner.

The CPU figure on the HOME page peaked at 28 %.

Not checked: Bluetooth and USB MIDI; long sessions; any other Elite.

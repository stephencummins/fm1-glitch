#!/bin/sh
# glitch-smk37: host checks for the SMK-37 Elite port (no hardware). Run from anywhere: sh tools/smk37-host/run.sh
set -e
here=$(cd "$(dirname "$0")" && pwd); root=$(cd "$here/../.." && pwd); out=${TMPDIR:-/tmp}/glitch-smk37-host; mkdir -p "$out"
inc="-I$root/app/synth -I$root/app/board-smk37 -I$root/sdk/include -I$root/app -I$root/sdk/config"
cc -std=gnu11 -O1 -w -DFM1_HOST_TEST $inc "$here/pattern_smk.c" "$here/pattern_stubs.c" "$root/app/glitch_dsp.c" \
    "$root/app/fx_echo.c" "$root/app/fx_reverb.c" -lm -o "$out/pattern_smk"
cc -std=gnu11 -O1 -w -I"$root/app/board-smk37" "$here/adc_shared_test.c" -o "$out/adc_shared_test"
"$out/pattern_smk"; "$out/adc_shared_test"
echo "smk37-host: all passed"

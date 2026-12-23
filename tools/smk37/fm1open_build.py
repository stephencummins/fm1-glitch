#!/usr/bin/env python3
"""Build an fm1_open firmware (e.g. GLITCH) with JieLi's LINUX toolchain (clang 4.0.1 pi32v2, the same
compiler as the Windows 2.5.3 kit the SDK's Build.ps1 pins), in a linux/amd64 Docker container.
Mirrors sdk/Build.ps1's compile + link + image steps; packaging is fm1open_pkg.py.

usage: fm1open_build.py SRC_ROOT [--board fm1|smk37] [--product ID] [--user-bytes N] [--ota FILE]
                                 [--toolchain DIR] [--image debian:bookworm-slim]
       output: SRC_ROOT/build/linux/{sdk.elf,sdk.map,app.bin,<name>.fwsc}

SRC_ROOT must look like GLITCH's: app/ (sources; app/synth excluded as Build.ps1 does), sdk/include,
sdk/lib/{libfm1_engine,libc,libcompiler_rt}.a, sdk/config/linker.ld.in, sdk/tools/pack/.
--board picks the identity default and the package layout; the app's own board code is up to SRC_ROOT.
"""
import argparse, hashlib, os, re, subprocess, sys
from pathlib import Path

FLAGS = ['-target', 'pi32v2', '-integrated-as', '-mcpu=r3', '-mfprev1', '-Wuninitialized',
         '-Wno-invalid-noreturn', '-fno-common', '-flto', '-fallow-pointer-null', '-fprefer-gnu-section',
         '-femulated-tls', '-Wno-shift-negative-value', '-Wframe-larger-than=2560', '-fms-extensions',
         '-fno-unwind-tables', '-ffunction-sections', '-fdata-sections', '-fmessage-length=0',
         '-cl-single-precision-constant', '-mllvm', '-pi32v2-large-program=true', '-D__GCC_PI32V2__', '-O2']
INCLUDE = ['sdk/include', 'sdk/include/libc', 'app/synth', 'sdk/config', 'app', 'app/board']
NO_LTO = {'app/screen.c', 'app/transfer.c', 'app/midi_router.c'}
OZ = {'app/project.c', 'app/transfer.c', 'app/samples.c', 'app/screen.c', 'app/presets.c',
      'app/midi_router.c', 'app/fm_factory.c', 'app/fm_library.c'}
LINK_OPTS = ['-flto', '--plugin-opt=-pi32v2-always-use-itblock=false', '--plugin-opt=-enable-ipra=true',
             '--plugin-opt=-pi32v2-merge-max-offset=4096', '--plugin-opt=-pi32v2-enable-simd=true', '--plugin-opt=mcpu=r3',
             '--plugin-opt=-global-merge-on-const', '--plugin-opt=-inline-threshold=5', '--plugin-opt=-inline-max-allocated-size=32',
             '--plugin-opt=-inline-normal-into-special-section=true',
             '--plugin-opt=-dont-used-symbol-list=malloc,free,sprintf,printf,puts,putchar',
             '--plugin-opt=-pi32v2-enable-rep-memop', '--plugin-opt=-emulated-tls', '--sort-common',
             '--plugin-opt=-pi32v2-large-program=true', '--plugin-opt=-pi32v2-csync-before-rti=true']

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('--board', default='fm1', choices=('fm1', 'smk37'))
    ap.add_argument('--product'); ap.add_argument('--user-bytes', type=lambda s: int(s, 0)); ap.add_argument('--ota')
    ap.add_argument('--toolchain', default=os.path.expanduser('~/.jieli/toolchain'))
    ap.add_argument('--image', default='debian:bookworm-slim'); ap.add_argument('--name', default=None)
    ap.add_argument('--board-dir', help="app-relative dir whose .c files replace app/board's same-named ones and whose "
                                        "headers come first (default for smk37: app/board-smk37 if present)")
    a = ap.parse_args()
    root = Path(a.src).resolve(); out = root / 'build' / 'linux'; (out / 'obj').mkdir(parents=True, exist_ok=True)
    for f in (out / 'obj').glob('*'): f.unlink()
    ver = (root / 'app/version.h').read_text()
    product = a.product or {'fm1': re.search(r'FM1_UPDATE_PRODUCT "([^"]+)"', ver).group(1),
                            'smk37': 'SMK-37 Elite_' + re.search(r'FM1_UPDATE_PRODUCT "FM-1_([^"]+)"', ver).group(1)[:7]}[a.board]
    user_bytes = a.user_bytes or {'fm1': 536576, 'smk37': 0x29000}[a.board]
    name = a.name or f'{root.name}-{a.board}'
    ctr = 'fm1open-' + hashlib.sha1(str(root).encode()).hexdigest()[:8]
    subprocess.run(['docker', 'rm', '-f', ctr], capture_output=True)
    subprocess.run(['docker', 'run', '-d', '--rm', '--name', ctr, '--platform', 'linux/amd64', '-v', f'{root}:/work',
                    '-v', f'{a.toolchain}:/opt/jieli:ro', '-w', '/work/build/linux', a.image, 'sleep', '3600'], check=True,
                   capture_output=True)
    def tc(tool, *args):
        r = subprocess.run(['docker', 'exec', '-w', '/work/build/linux', ctr, f'/opt/jieli/pi32v2/bin/{tool}', *args],
                           capture_output=True, text=True)
        if r.returncode:
            sys.stderr.write(r.stdout + r.stderr); subprocess.run(['docker', 'rm', '-f', ctr], capture_output=True)
            raise SystemExit(f'{tool} failed')
        return r.stdout
    try:
        bdir = a.board_dir or ('app/board-smk37' if a.board == 'smk37' and (root / 'app/board-smk37').is_dir() else None)
        inc = list(INCLUDE)
        if bdir: inc.insert(inc.index('app/board'), bdir)
        flags = FLAGS + [f'-I/work/{d}' for d in inc]
        allsrc = sorted(p.relative_to(root).as_posix() for p in (root / 'app').rglob('*')
                        if p.suffix in ('.c', '.S') and not p.relative_to(root).as_posix().startswith('app/synth/'))
        if bdir:
            mine = {Path(x).name for x in allsrc if x.startswith(bdir + '/') and x.count('/') == bdir.count('/') + 1}
            srcs = [x for x in allsrc if not (x.startswith('app/board/') and Path(x).name in mine)
                    and (not x.startswith(bdir + '/') or Path(x).name in mine)]
            print(f'board dir {bdir}: replaces app/board/{{{",".join(sorted(mine))}}}', flush=True)
        else:
            srcs = [x for x in allsrc if not re.match(r'app/board-[^/]+/', x)]
        objs = []
        for i, s in enumerate(srcs):
            o = f'obj/{i}_' + re.sub(r'[^a-zA-Z0-9._-]', '_', s) + '.obj'
            opt = list(flags)
            if s in NO_LTO: opt += ['-fno-lto']
            if Path(s).name == 'panel.c' and '/board' in s: opt += ['-fno-lto', '-fno-pic']   # keeps fm1_io_trs_midi_enabled over the SDK's weak one
            opt += ['-fwrapv', '-fno-fast-math', '-ffp-contract=off']
            if s in OZ: opt += ['-Oz']
            if s == 'app/screen.c': opt += ['-fno-inline-functions']
            print('compile', s, flush=True)
            tc('clang', *opt, '-c', f'/work/{s}', '-o', o); objs.append(o)
        # identity: fm1_layout {user_bytes, update_family 7}, build id (sha256 over app/ + sdk manifest), update identity
        h = hashlib.sha256()
        h.update(hashlib.sha256((root / 'sdk/manifest.json').read_bytes()).hexdigest().encode())
        for p in sorted((root / 'app').rglob('*')):
            if p.is_file(): h.update(p.relative_to(root).as_posix().encode() + hashlib.sha256(p.read_bytes()).hexdigest().encode())
        bid = h.digest()
        ident = (out / 'build_identity.c')
        ident.write_text('#include "layout.h"\n'
                         f'const struct fm1_firmware_layout fm1_layout = {{{user_bytes}U,7U}};\n'
                         'const unsigned char fm1_build_id[32] = {' + ','.join(f'0x{b:02x}' for b in bid) + '};\n'
                         f'const unsigned char fm1_update_identity[27] = "{product}";\n')
        tc('clang', *flags, '-c', 'build_identity.c', '-o', 'obj/build_identity.obj'); objs.append('obj/build_identity.obj')
        lds = (root / 'sdk/config/linker.ld.in').read_text().replace('@SBC_DECODER@', 'sbc_decoder\n') \
            .replace('@ACL_TX_EXTRA@', ' + 1024').replace('@ACL_RX_EXTRA@', ' + 4096')
        (out / 'linker').write_text(lds)
        print('link', flush=True)
        tc('ld', '--plugin', '/opt/jieli/pi32v2/bin/LLVMgold.so', '-o', 'sdk.elf', *objs, *LINK_OPTS, '--start-group',
           '--whole-archive', '/work/sdk/lib/libfm1_engine.a', '--no-whole-archive', '/work/sdk/lib/libc.a',
           '/work/sdk/lib/libcompiler_rt.a', '--end-group', '--gc-sections', '-Tlinker', '-M=sdk.map',
           '--undefined=connectivity_wl82_bluetooth_start', '--undefined=audio_app_bluetooth_open',
           '--undefined=bt_get_local_name', '--undefined=bt_get_mac_addr')
        nm = tc('nm', '--print-size', 'sdk.elf')
        app = b''
        for sec in ('text', 'data', 'ram0_data', 'cache_ram_data'):
            tc('objcopy', '-O', 'binary', '-j', f'.{sec}', 'sdk.elf', f'{sec}.bin')
            app += (out / f'{sec}.bin').read_bytes(); (out / f'{sec}.bin').unlink()
        (out / 'app.bin').write_bytes(app)
        (out / 'sdk.nm').write_text(nm)
        print(f'app image {len(app)} B; identity {product}; user_bytes {user_bytes:#x}')
    finally:
        subprocess.run(['docker', 'rm', '-f', ctr], capture_output=True)
    here = Path(__file__).resolve().parent
    cmd = [sys.executable, str(here / 'fm1open_pkg.py'), str(out / 'app.bin'), str(root / 'sdk/tools/pack'),
           str(out / f'{name}.fwsc'), '--product', product, '--board', a.board, '--user-bytes', str(user_bytes)]
    if a.ota: cmd += ['--ota', a.ota]
    subprocess.run(cmd, check=True)

main()

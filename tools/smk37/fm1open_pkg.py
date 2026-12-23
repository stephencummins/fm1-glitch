#!/usr/bin/env python3
"""Package an fm1_open (M-VAVE FM-1 open SDK) app image as a .fwsc: a Python port of the SDK's
sdk/Package.cs (GPL-3.0-only WITH GPL-3.0-linking-exception, (c) M-VAVE), plus an SMK-37 Elite layout.

usage: fm1open_pkg.py APP.bin PACK_DIR OUT.fwsc --product ID [--board fm1|smk37] [--user-bytes N]
       fm1open_pkg.py --extract-app PKG.fwsc OUT.bin          (app image back out of a package)

PACK_DIR holds the SDK's uboot.boot (14488 B), boot-config.bin (721), cfg_tool.bin (383), ota.bin.
APP.bin = the ELF's .text, .data, .ram0_data, .cache_ram_data, concatenated (llvm-objcopy -O binary).

--board fm1    byte-for-byte Package.cs: VM after the app, BTIF, USER = [0xFF000-524 KiB, 0xFF000).
--board smk37  the SMK-37 Elite's own regions (M-VAVE's SMK-37 Elite_016 layout, as AISLING packages it):
               app area to 0x9D000, VM 0x9D000-0xC0000, BTIF 0xC0000, USRTRIM 0xC1000 (declared, kept),
               USER (fm1_open's, under EXT_RESERVED) inside USRFLASH at 0xC2000, USR 0xF4000 (declared, kept).
               The app's fm1_layout.user_bytes must equal --user-bytes (default 0x29000, all of USRFLASH).
The fm1_open runtime finds USER by name (mnt/sdfile/EXT_RESERVED/user) and requires: 4 KiB aligned,
size == fm1_layout.user_bytes, VM >= 32 KiB, and USER at least 4 KiB past the end of VM.
"""
import argparse, os, struct, sys

AREA, ENTRY, APPDATA = 0x4000, 0x02000120, 0x120
FLASH_LIMIT, BT_SIZE, MIN_VM = 0xFF000, 4096, 32768
PUBLIC_CODE = 0x980F                     # chip key: the FM-1's and the SMK-37 Elite's
FM1_USER = 536576

def crc(b, o=0, n=None, c=0):
    n = len(b) - o if n is None else n
    for x in b[o:o + n]:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) if c & 0x8000 else c << 1
            c &= 0xFFFF
    return c

def cipher(b, o, n, key):
    for i in range(o, o + n):
        b[i] ^= key & 0xFF
        key = ((key << 1) ^ (0x1021 if key & 0x8000 else 0)) & 0xFFFF

def ru(v, a): return (v + a - 1) // a * a

class Image:
    def __init__(s, n, fill): s.b = bytearray([fill]) * n
    def num(s, o, v, w): s.b[o:o + w] = (v & ((1 << 8 * w) - 1)).to_bytes(w, "little")
    def copy(s, o, d): s.b[o:o + len(d)] = d
    def checksum(s, field, o, n): s.num(field, crc(s.b, o, n), 2)
    def record(s, o, name, c, addr, size, attr, last, extra):
        s.b[o:o + 32] = bytes(32)
        s.num(o + 2, c, 2); s.num(o + 4, addr, 4); s.num(o + 8, size, 4)
        s.num(o + 12, attr, 2); s.num(o + 14, last, 2)
        s.b[o + 16:o + 32] = b"\xff" * 16
        s.copy(o + 16, name.encode()); s.b[o + 16 + len(name)] = 0   # (12-char names: NUL lands at +28,
        if extra is not None: s.num(o + 28, extra, 4)                  #  then extra overwrites it, as in C#)
        s.checksum(o, o + 2, 30)

def res(d, name, size=None):
    b = open(os.path.join(d, name), "rb").read()
    if size is not None and len(b) != size: raise SystemExit(f"unexpected SDK resource {name}: {len(b)} B")
    return b

def encode_boot(plain):
    r = bytearray(plain); banks = struct.unpack_from("<H", plain, 0)[0]; prev = banks * 16
    for i in range(banks):
        h = i * 16; ln = struct.unpack_from("<H", plain, h + 2)[0]; st = struct.unpack_from("<i", plain, h + 8)[0]
        if not ln or st < prev or st > len(plain) - ln or crc(plain, h, 14) != struct.unpack_from("<H", plain, h + 14)[0] \
                or crc(plain, st, ln) != struct.unpack_from("<H", plain, h + 12)[0]:
            raise SystemExit("invalid boot bank")
        cipher(r, h, 16, 0xFFFF); cipher(r, st, ln, 0xFFFF); prev = st + ln
    return bytes(r)

def build_flash(app, d, end, layout):
    boot, config, tool = res(d, "uboot.boot", 14488), res(d, "boot-config.bin", 721), res(d, "cfg_tool.bin", 383)
    img, settings = Image(end, 255), Image(34 + len(config), 0)
    for bit in range(16):
        settings.b[bit] = 16
        settings.b[16 + bit] = 16 ^ (255 if ((PUBLIC_CODE >> bit) & 1) == 0 else 0)
    settings.checksum(32, 0, 32); settings.copy(34, config)
    img.copy(0, bytes([0, 0, 0x20, 2, 0x2f, 0x10, 0x4c, 0xc9, 0, 0xf0, 0x0f, 0, 0x10, 0x10, 0xa4, 0xff,
                       0x4e, 0x5d, 0x0b, 0x41, 0xe0, 0xcd, 0x78, 0x1d, 0xc8, 0x56, 0x41, 0x7f, 0xb3, 0x67, 0xcf, 0x9f]))
    img.checksum(0, 2, 30)
    cfg_at = 160 + len(boot)
    img.record(32, "uboot.boot", crc(boot), 160, len(boot), 0, 0, None)
    img.record(64, "isd_config.ini", crc(settings.b), cfg_at, len(settings.b), 0x8002, 0, None)
    img.record(96, "app_dir_head", 65535, AREA, 0xFFFFFFFF, 0xff81, 0, None)
    img.record(128, "key_mac", 65535, FLASH_LIMIT, 4096, 0x0112, 65535, None)
    for p in range(0, 160, 32): cipher(img.b, p, 32, 65535)
    img.copy(160, encode_boot(boot)); img.copy(cfg_at, settings.b)
    payload = APPDATA + len(app) + len(tool); a = AREA + APPDATA
    img.copy(a, app); img.copy(a + len(app), tool)
    regs = [("app.bin", crc(app), APPDATA, len(app), 0xff82, 0, None),
            ("cfg_tool.bin", crc(tool), APPDATA + len(app), len(tool), 0xff82, 0, None)] + layout["regions"]
    if 32 * (1 + len(regs)) > APPDATA: raise SystemExit("too many region descriptors for the 0x120 entry block")
    for i, r in enumerate(regs): img.record(AREA + 32 * (i + 1), *r)
    img.record(AREA, "app_area_head", crc(img.b, AREA + 32, payload - 32), ENTRY, payload, 0xff83, 0, None)
    reserved = AREA + payload
    img.record(reserved + 32, "USER", 65535, layout["user_at"], layout["user_bytes"], 0x8192, 1, 0x4f545541)
    img.record(reserved, "EXT_RESERVED", crc(img.b, reserved + 32, 32), 32, 64, 0xff93, 1, None)
    for p in range(0, payload + 64, 32):
        cipher(img.b, AREA + p, min(32, payload + 64 - p), PUBLIC_CODE ^ (p >> 2))
    return img

def wrap(flash, loader, product):
    if not 1 <= len(loader) < 32768: raise SystemExit("invalid update loader")
    loader_at = 1024 + ru(len(flash.b), 32); total = loader_at + ru(len(loader), 32)
    u = Image(total, 255); u.b[0:224] = bytes(224)
    for i, (data, name) in enumerate(((bytes(flash.b), "flash.bin"), (loader, "ota.bin"))):
        r = 64 + i * 80
        u.num(r, 0 if i == 0 else 100, 2); u.num(r + 2, i, 2); u.num(r + 4, crc(data), 2)
        u.num(r + 8, 1024 if i == 0 else loader_at, 4); u.num(r + 12, len(data), 4); u.num(r + 16, ru(len(data), 32), 4)
        u.copy(r + 64, name.encode()); cipher(u.b, r, 80, 65535)
    u.num(4, total, 4); u.num(8, 2, 2); u.num(10, 4, 2); u.num(12, 512, 4)
    u.copy(16, b"AC791N"); u.checksum(2, 64, 160); u.checksum(0, 2, 62); cipher(u.b, 0, 64, 65535)
    u.copy(1024, flash.b); u.copy(loader_at, loader)
    out = bytearray()
    for s in range(total):                  # one identity marker after each of the first 20 0x2F-byte blocks
        out.append(u.b[s])
        if s < 940 and (s + 1) % 47 == 0:
            i = s // 47
            out.append((ord(product[i]) + i + 1) & 0xFF if i < len(product) else 125)
    return bytes(out)

def layout_for(board, app_len, user_bytes):
    tool = 383
    if board == "fm1":
        if user_bytes != FM1_USER: raise SystemExit("fm1: user_bytes must be 536576 (Package.cs)")
        image = ru(AREA + APPDATA + app_len + tool + 64, 4096)
        user_at = FLASH_LIMIT - user_bytes; vm_end = user_at - BT_SIZE
        if image > vm_end - MIN_VM: raise SystemExit("fm1: insufficient settings space")
        regions = [("VM", 65535, image, vm_end - image, 0x8112, 0, MIN_VM),
                   ("PRCT", 65535, 0, image, 0x8292, 0, 0x45444f43),
                   ("BTIF", 65535, vm_end, BT_SIZE, 0x8192, 1, 0x4f545541)]
        return dict(end=image, user_at=user_at, user_bytes=user_bytes, regions=regions)
    if board == "smk37":
        app_end, vm_end, user_lo, user_hi = 0x9D000, 0xC0000, 0xC2000, 0xEB000   # USRFLASH = [0xC2000, 0xEB000)
        image = ru(AREA + APPDATA + app_len + tool + 64, 4096)
        if image > app_end: raise SystemExit(f"smk37: image {image:#x} past the app area's end {app_end:#x}")
        if user_bytes % 4096 or not 4096 <= user_bytes <= user_hi - user_lo:
            raise SystemExit(f"smk37: user_bytes must be 4 KiB multiples up to {user_hi - user_lo:#x}")
        # Descriptors and attributes exactly as M-VAVE's SMK-37 Elite_016 package (AISLING's BOARDS["smk37"]),
        # less USRFLASH, whose start fm1_open's USER (under EXT_RESERVED) takes; the last one ends the list.
        regions = [("VM", 65535, app_end, vm_end - app_end, 0x8112, 0, MIN_VM),
                   ("PRCT", 65535, 0, app_end, 0x8292, 0, 0x45444f43),
                   ("BTIF", 65535, 0xC0000, 0x1000, 0x8292, 0, 0x4f545541),
                   ("USRTRIM", 65535, 0xC1000, 0x1000, 0x8192, 0, None),
                   ("USR", 65535, 0xF4000, 0xA000, 0x8192, 1, None)]
        # AISLING's update loader refuses (-3) a flash.bin shorter than the whole app area: pad with 0xFF
        return dict(end=app_end, user_at=user_lo, user_bytes=user_bytes, regions=regions)
    raise SystemExit(f"unknown board {board}")

def extract_app(pkg):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import importlib.util
    spec = importlib.util.spec_from_file_location("chk", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fwsc_check.py"))
    raw = open(pkg, "rb").read()
    # minimal unwrap (20 marker blocks, as Package.cs writes)
    img = bytearray()
    for i in range(20): img += raw[i * 48:i * 48 + 47]
    img += raw[20 * 48:]
    def enc(b, key=0xFFFF):
        b = bytearray(b); cipher(b, 0, len(b), key); return bytes(b)
    f0 = enc(img[64:144]); off, size = struct.unpack_from("<II", f0, 8)
    fl = bytearray(img[off:off + size])
    head = fl[AREA:AREA + 32]; cipher(head, 0, 32, PUBLIC_CODE)
    payload = struct.unpack_from("<I", head, 8)[0]
    area = fl[AREA:AREA + payload + 64]
    for p in range(0, payload + 64, 32): cipher(area, p, min(32, payload + 64 - p), PUBLIC_CODE ^ (p >> 2))
    app_e = area[32:64]; app_off, app_len = struct.unpack_from("<II", app_e, 4)
    return bytes(area[app_off:app_off + app_len]), "".join(chr((raw[i * 48 + 47] - i - 1) & 0xFF) for i in range(20) if raw[i * 48 + 47] != 125)

def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--extract-app":
        app, ident = extract_app(sys.argv[2]); open(sys.argv[3], "wb").write(app)
        print(f"app image {len(app)} B, identity {ident}"); return
    ap = argparse.ArgumentParser()
    ap.add_argument("app"); ap.add_argument("pack"); ap.add_argument("out")
    ap.add_argument("--product", required=True); ap.add_argument("--board", default="fm1", choices=("fm1", "smk37"))
    ap.add_argument("--user-bytes", type=lambda s: int(s, 0))
    ap.add_argument("--ota", help="update loader to ship instead of PACK_DIR/ota.bin (e.g. AISLING's SMK-guarded one)")
    a = ap.parse_args()
    app = open(a.app, "rb").read()
    ub = a.user_bytes if a.user_bytes is not None else (FM1_USER if a.board == "fm1" else 0x29000)
    if len(a.product) > 20: raise SystemExit("identity: at most 20 characters (20 marker blocks)")
    if a.board == "smk37" and not a.product.startswith("SMK-37 Elite_"):
        raise SystemExit("smk37: the identity must start 'SMK-37 Elite_' so installers refuse it on an FM-1 (and FM-1 packages on it)")
    lay = layout_for(a.board, len(app), ub)
    flash = build_flash(app, a.pack, lay["end"], lay)
    pkg = wrap(flash, open(a.ota, "rb").read() if a.ota else res(a.pack, "ota.bin"), a.product)
    open(a.out, "wb").write(pkg)
    print(f"{a.out}: {len(pkg)} B, board {a.board}, identity {a.product}, image {lay['end']:#x}, "
          f"USER [{lay['user_at']:#x}, {lay['user_at'] + lay['user_bytes']:#x})")

main()

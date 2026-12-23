#!/usr/bin/env python3
"""Inspect a JieLi AC791N .fwsc (FM-1 / SMK-37 family) and judge it against an SMK-37 Elite's flash.

usage: fwsc_check.py PACKAGE [--key 0x980F] [--board smk37|fm1]

Prints the identity, the ufw files, flash.bin's head entries, the app area's region descriptors and any
EXT_RESERVED entries (fm1_open's USER area), then checks every declared region against the board's
protected ranges. Exit 0 = nothing declared over a protected range, 1 = conflicts, 2 = unreadable.

Formats (all CRC16 poly 0x1021 init 0; ENC = JieLi's stream cipher, its own inverse):
  .fwsc   the ufw image with one identity marker byte after each of the first n 0x2F-byte blocks
  ufw     0x40 header (ENC 0xFFFF; total @4, file count @8, chip "AC791N" @16) + 0x50-byte file entries (ENC)
  flash   head [0,0x4000): 32-byte JLFS entries at 0,32..128 (ENC 0xFFFF each)
          app area 0x4000..: SFC = ENC per 32-byte block, key ^ (block offset >> 2), offsets from 0x4000
  entry   +0 hdr crc, +2 data crc, +4 address, +8 size, +12 attr, +14 index, +16 name (NUL or 12 chars),
          +28 packer extra (VM size, "CODE", "AUTO")
Sources: SEQ-1's sdk/Package.cs (GPL-3.0 w/ linking exception) and AISLING's tools/fm1pkg_make.py (GPL-3.0).
"""
import argparse, struct, sys

BLK, KEEP = 0x30, 0x2F
PROTECTED = {   # [lo, hi), why
    # (lo, hi, the descriptor name that may declare exactly this range, why)
    "smk37": [(0x00000, 0x04000, None, "head: SPL, isd_config, chip key"),
              (0xC0000, 0xC1000, "BTIF", "BTIF: Bluetooth pairings"),
              (0xC1000, 0xC2000, "USRTRIM", "USRTRIM: per-key velocity calibration (unrecoverable without a backup)"),
              (0xF4000, 0xFE000, "USR", "USR: stock resources"),
              (0xFF000, 0x100000, None, "key_mac")],
    "fm1":   [(0x00000, 0x04000, None, "head: SPL, isd_config, chip key"),
              (0xFF000, 0x100000, None, "key_mac")],
}

def crc16(b, c=0):
    for x in b:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) if c & 0x8000 else c << 1
            c &= 0xFFFF
    return c

def enc(b, key=0xFFFF):
    o = bytearray(b)
    for i in range(len(o)):
        o[i] ^= key & 0xFF
        key = ((key << 1) ^ (0x1021 if key & 0x8000 else 0)) & 0xFFFF
    return bytes(o)

def sfc(b, key):
    return b"".join(enc(b[i:i + 32], key ^ (i >> 2)) for i in range(0, len(b), 32))

def unwrap(raw):
    """(identity, logical ufw image)"""
    for n in range(20, 64):                         # marker blocks: find n whose header decodes
        if n * BLK > len(raw): break
        img = bytearray()
        for i in range(n): img += raw[i * BLK:i * BLK + KEEP]
        img += raw[n * BLK:]
        h = enc(bytes(img[:0x40]))
        if h[16:22] == b"AC791N" and crc16(h[2:0x40]) == struct.unpack_from("<H", h, 0)[0] \
                and struct.unpack_from("<I", h, 4)[0] == len(img):
            ident = "".join(chr((raw[i * BLK + KEEP] - i - 1) & 0xFF) for i in range(n)
                            if raw[i * BLK + KEEP] != 0x7D)
            return ident, bytes(img)
    raise SystemExit("not a .fwsc: no ufw header decodes")

def ufw_files(img):
    h = enc(img[:0x40]); n = struct.unpack_from("<H", h, 8)[0]; out = {}
    for i in range(n):
        e = enc(img[0x40 + i * 0x50:0x40 + (i + 1) * 0x50])
        typ, idx, crc, _, off, size = struct.unpack_from("<HHHHII", e, 0)
        name = e[0x40:].split(b"\0")[0].decode(errors="replace")
        out[name] = img[off:off + size]
        ok = "ok" if crc16(out[name]) == crc else "CRC BAD"
        print(f"  ufw file {name:10s} type {typ:3d} at {off:#08x} size {size:7d}  crc {ok}")
    return out

def entry(b):
    crc_d, addr, size, attr, idx = struct.unpack_from("<HIIHH", b, 2)
    raw = b[16:28]; name = raw.split(b"\0")[0].split(b"\xff")[0].decode(errors="replace")
    return dict(name=name, crc=crc_d, addr=addr, size=size, attr=attr, idx=idx,
                ok=crc16(b[2:32]) == struct.unpack_from("<H", b, 0)[0], extra=b[28:32])

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("pkg"); ap.add_argument("--key", type=lambda s: int(s, 0), default=0x980F)
    ap.add_argument("--board", choices=PROTECTED, default="smk37"); a = ap.parse_args()
    ident, img = unwrap(open(a.pkg, "rb").read())
    print(f"{a.pkg}\n  identity {ident!r}")
    files = ufw_files(img)
    fl = files.get("flash.bin") or sys.exit("no flash.bin")
    print(f"  flash.bin writes [0, {len(fl):#x})")
    regions = [("flash.bin (written)", 0, len(fl))]
    print("  head entries:")
    for o in range(32, 160, 32):
        e = entry(enc(fl[o:o + 32]))
        if e["ok"]: print(f"    {e['name']:16s} addr {e['addr']:#09x} size {e['size']:#09x} attr {e['attr']:#06x}")
    hd = entry(sfc(fl[0x4000:0x4020], a.key))
    if not hd["ok"]:
        print("  app area does not decode with this key"); sys.exit(2)
    blk = sfc(fl[0x4000:0x4000 + hd["size"] + 0x200], a.key)
    print(f"  app_area_head entry {hd['addr']:#x} size {hd['size']:#x}")
    def walk(base, limit, where):
        o = base
        while o + 32 <= limit:
            e = entry(blk[o:o + 32])
            if not e["ok"] or not e["name"]: break
            ext = e["extra"]; ext = ext.decode() if all(32 <= c < 127 for c in ext) else ext.hex()
            print(f"    {where}{e['name']:14s} addr {e['addr']:#09x} size {e['size']:#09x} attr {e['attr']:#06x} idx {e['idx']} {ext}")
            if e["name"] not in ("app.bin", "cfg_tool.bin", "PRCT", "EXT_RESERVED", "cfg"):
                regions.append((e["name"], e["addr"], e["size"]))
            yield e; o += 32
    print("  app area entries:")
    ents = list(walk(32, hd["size"], ""))
    # fm1_open: EXT_RESERVED sits right after the app_area_head block (SEQ-1 Package.cs)
    ext = entry(blk[hd["size"]:hd["size"] + 32])
    if ext["ok"] and ext["name"] == "EXT_RESERVED":
        print("  EXT_RESERVED entries (fm1_open finds its USER area here: mnt/sdfile/EXT_RESERVED/user):")
        list(walk(hd["size"] + 32, hd["size"] + 32 + ext["size"], "  "))
    bad = 0
    print(f"  against the {a.board}'s protected ranges:")
    for name, lo, size in regions:
        hi = lo + size
        for plo, phi, own, why in PROTECTED[a.board]:
            if (name, lo, hi) == (own, plo, phi): continue       # the board's own region, declared in place
            if lo < phi and plo < hi and not (name.startswith("flash.bin") and plo == 0):
                print(f"    CONFLICT {name} [{lo:#x},{hi:#x}) overlaps [{plo:#x},{phi:#x}) {why}"); bad = 1
    print("    (flash.bin always covers the head; whether the head is written depends on the update loader)")
    print("  verdict:", "CONFLICTS" if bad else "no declared region overlaps a protected range")
    model = ident.split("_")[0]
    want = {"smk37": "SMK-37 Elite", "fm1": "FM-1"}[a.board]
    if model != want:
        print(f"  identity model {model!r} is not {want!r}: installers that check the model refuse it on this board")
    sys.exit(bad)

main()

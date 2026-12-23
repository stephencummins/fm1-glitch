#!/usr/bin/env python3
"""Check that interrupt code reachable from given roots stays out of flash (XIP), as the fm1_open SDK requires of
anything that may run while it programs flash (audio, the panel scan). Reads `objdump -d sdk.elf` (JieLi's).

usage: isr_sram_check.py sdk.dis ROOT [ROOT...]
Follows direct calls and branches to other functions; flags any operand that resolves into flash
(0x02000000-0x02100000) - a call, a jump, or a constant address (data in flash: a const table not in SRAM).
Indirect calls (call rN) cannot be followed: name their targets as roots. Exit 1 if anything is in flash."""
import re, sys
FLASH = (0x02000000, 0x02100000)
funcs, cur = {}, None
for line in open(sys.argv[1], errors="replace"):
    m = re.match(r"^([A-Za-z_.$][\w.$]*):$", line.strip())
    if m: cur = m.group(1); funcs.setdefault(cur, []); continue
    if cur and re.match(r"\s+[0-9a-f]+:", line): funcs[cur].append(line.rstrip())
addr_of = {}
for f, ls in funcs.items():
    if ls: addr_of[f] = int(ls[0].split(":")[0], 16)
seen, todo, bad = set(), list(sys.argv[2:]), []
while todo:
    f = todo.pop()
    if f in seen: continue
    seen.add(f)
    if f not in funcs: bad.append((f, "not found (inlined away, or renamed)", "")); continue
    a = addr_of.get(f, 0)
    if FLASH[0] <= a < FLASH[1]: bad.append((f, f"function itself is in flash at {a:#x}", ""))
    for ln in funcs[f]:
        for m in re.finditer(r"<([^ >+:]+)(?:\+0x[0-9A-Fa-f]+)? : ([0-9a-f]+) >", ln):
            sym, v = m.group(1), int(m.group(2), 16)
            if FLASH[0] <= v < FLASH[1]:
                bad.append((f, f"references {sym} in flash ({v:#x})", ln.strip()))
            elif sym in funcs and sym != f and ("call" in ln or "goto" in ln):
                todo.append(sym)
print(f"checked {len(seen)} functions from {', '.join(sys.argv[2:])}: " + ", ".join(sorted(seen)))
for f, why, ln in bad: print(f"  FLASH: {f}: {why}\n         {ln}")
print("verdict:", "FAIL" if bad else "all reachable code and referenced data are outside flash")
sys.exit(1 if bad else 0)

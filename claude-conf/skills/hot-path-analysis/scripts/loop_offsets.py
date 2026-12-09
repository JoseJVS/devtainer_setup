#!/usr/bin/env python3
"""Show where the loops of focus functions sit relative to 32- and 64-byte lines.

Usage: loop_offsets.py <a.o|bin> [<b.o|bin>] --filter REGEX [--samples A.txt [--samples B.txt]]

A loop is found from a backward branch inside the function: its target is the
loop head, the branch is the loop end. For each loop prints the head address,
head mod 32 and mod 64, the loop size in bytes and how many 64-byte lines it
spans. With two files the loops are paired in order, and loops whose head moved
within its 32/64-byte line are marked MOVED: those are the candidates for a
layout-only timing difference, weighted by their profile share.
--samples (one per file, in file order) reads the output of
  perf script -i perf.data -F ip,sym,symoff --no-demangle > A.txt
recorded on that binary, and prints each loop's share of all samples (the
innermost loop containing the sample address counts it). Use linked binaries for final addresses; object files show
offsets relative to the section, which match the final mod-64 placement only
when the section start is 64-byte aligned.
"""
import argparse, collections, re, subprocess

def loops(path, rx):
    out = subprocess.run(['objdump', '-dC', '--no-show-raw-insn', path],
                         capture_output=True, text=True, check=True).stdout
    res, func = {}, None
    mangled = {}
    for line in out.splitlines():
        m = re.match(r'^([0-9a-f]+) <(.*)>:$', line)
        if m:
            func = m.group(2) if rx.search(m.group(2)) else None
            if func:
                res[func] = {'start': int(m.group(1), 16), 'loops': [], 'mangled': set()}
            continue
        if not func:
            continue
        i = re.match(r'^\s*([0-9a-f]+):\s+(j\w+)\s+([0-9a-f]+) <', line)
        if i:
            at, tgt = int(i.group(1), 16), int(i.group(3), 16)
            if res[func]['start'] <= tgt < at:
                res[func]['loops'].append((tgt, at))
    syms = subprocess.run(['nm', path], capture_output=True, text=True).stdout.split()
    syms = [x for x in syms if len(x) > 2]
    dm = subprocess.run(['c++filt'], input='\n'.join(syms), capture_output=True, text=True).stdout.splitlines()
    for raw, d in zip(syms, dm):
        if d in res:
            res[d]['mangled'].add(raw)
    for f in res.values():
        ends = {}
        for head, end in f['loops']:          # several back edges to one head: one loop
            ends[head] = max(end, ends.get(head, end))
        f['loops'] = sorted(ends.items())
    return res

def read_samples(path):
    """Counter of (mangled symbol, offset) from perf script -F ip,sym,symoff output."""
    c, total = collections.Counter(), 0
    for line in open(path):
        m = re.search(r'\s(\S+)\+0x([0-9a-f]+)\s*$', line)
        total += 1
        if m:
            c[(m.group(1), int(m.group(2), 16))] += 1
    return c, total

def loop_shares(ls, func_mangled_names, samples):
    """Share of all samples per loop index (innermost containing loop)."""
    if not samples:
        return None
    c, total = samples
    shares = collections.Counter()
    for (sym, off), n in c.items():
        if sym not in func_mangled_names:
            continue
        addr = ls['start'] + off
        inside = [(end - head, k) for k, (head, end) in enumerate(ls['loops']) if head <= addr <= end + 1]
        if inside:
            shares[min(inside)[1]] += n
    return {k: v / max(total, 1) for k, v in shares.items()}

def show(tag, f, ls, other=None, shares=None):
    print(f"{tag} {f} start 0x{ls['start']:x} (mod 64 = {ls['start'] % 64})")
    for k, (head, end) in enumerate(ls['loops']):
        lines = end // 64 - head // 64 + 1
        mark = ''
        if other is not None and k < len(other):
            oh = other[k][0]
            if oh % 32 != head % 32 or oh % 64 != head % 64:
                mark = f'  MOVED (was mod32 {oh % 32}, mod64 {oh % 64})'
        share = f'  samples {100 * shares.get(k, 0):5.1f}%' if shares is not None else ''
        print(f'    loop {k}: head 0x{head:x} mod32 {head % 32:2d} mod64 {head % 64:2d} '
              f'size {end - head + 2:4d} B, {lines} line(s){share}{mark}')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('files', nargs='+'); ap.add_argument('--filter', required=True)
    ap.add_argument('--samples', action='append', default=[])
    o = ap.parse_args()
    rx = re.compile(o.filter)
    samples = [read_samples(p) for p in o.samples] + [None, None]
    a = loops(o.files[0], rx)
    sh = lambda ls, smp: loop_shares(ls, ls['mangled'], smp)
    if len(o.files) == 1:
        for f, ls in a.items():
            show('A', f, ls, shares=sh(ls, samples[0]))
        return
    b = loops(o.files[1], rx)
    for f, ls in a.items():
        show('A', f, ls, shares=sh(ls, samples[0]))
        if f in b:
            show('B', f, b[f], ls['loops'], shares=sh(b[f], samples[1]))

main()

#!/usr/bin/env python3
"""List which functions the compiler inlined into each function, from DWARF.

Usage: inlined_into.py <file.o|binary> [--filter REGEX] [--nested]

Positive evidence of inlining (needs -g): every DW_TAG_inlined_subroutine
inside a concrete function (one with code, DW_AT_low_pc or DW_AT_ranges) names
the inlined callee through DW_AT_abstract_origin. Complements
call_targets.py, which shows what was NOT inlined. Clones with their own
linkage name (OpenMP bodies `foo._omp_fn.0`, `foo.constprop.0`) are listed as
separate entries: filter with a regex that matches them too. --nested prints
every inlined instance as a tree in DWARF order (callees inlined into inlined
callees, indented under their parent).
Limits: split DWARF (.dwo files) and dwz-compressed debug files (references
into a supplementary file, shown as `?alt`) are not resolved; with no
inlining data at all the script warns.
"""
import argparse, collections, re, subprocess, sys

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file'); ap.add_argument('--filter'); ap.add_argument('--nested', action='store_true')
    o = ap.parse_args()
    out = subprocess.run(['readelf', '--wide', '--debug-dump=info', o.file],
                         capture_output=True, text=True, check=True).stdout
    dies, order = {}, []
    cur = None
    for line in out.splitlines():
        m = re.match(r'^\s*<(\d+)><([0-9a-f]+)>: Abbrev Number: (\d+)(?: \((DW_TAG_\w+)\))?', line)
        if m:
            cur = {'depth': int(m.group(1)), 'off': int(m.group(2), 16), 'tag': m.group(4) or 'null', 'a': {}}
            dies[cur['off']] = cur; order.append(cur)
            continue
        a = re.match(r'^\s*<[0-9a-f]+>\s+(DW_AT_\w+)\s*:\s*(.*)$', line)
        if a and cur is not None:
            cur['a'][a.group(1)] = a.group(2).strip()
    def ref(v):
        if v and '<alt' in v:
            return 'alt'
        m = re.search(r'<0x([0-9a-f]+)>', v or '')
        return int(m.group(1), 16) if m else None
    def strval(v):
        if not v:
            return v
        v = v.split('): ')[-1] if '): ' in v else v
        return re.sub(r'^\(\w+\)\s*', '', v)          # DW_FORM_string: "(string) abs"
    def name(off, seen=0):
        if off == 'alt':
            return '?alt'
        d = dies.get(off)
        if d is None or seen > 8:
            return None
        a = d['a']
        n = strval(a.get('DW_AT_linkage_name') or a.get('DW_AT_MIPS_linkage_name'))
        if n:
            return n
        for k in ('DW_AT_abstract_origin', 'DW_AT_specification'):
            if k in a:
                r = name(ref(a[k]), seen + 1)
                if r:
                    return r
        return strval(a.get('DW_AT_name'))
    mangled = set()
    res = collections.OrderedDict()
    tree = {}
    stack = []   # (depth, concrete function name or None, inline depth)
    for d in order:
        while stack and stack[-1][0] >= d['depth']:
            stack.pop()
        if d['tag'] == 'DW_TAG_subprogram':
            concrete = 'DW_AT_low_pc' in d['a'] or 'DW_AT_ranges' in d['a']
            n = name(d['off']) if concrete else None
            if n:
                mangled.add(n); res.setdefault(n, collections.Counter())
            stack.append((d['depth'], n, 0))
        elif d['tag'] == 'DW_TAG_inlined_subroutine':
            outer = next((s for s in reversed(stack) if s[1]), None)
            idepth = (stack[-1][2] if stack else 0) + 1
            if outer:
                callee = name(ref(d['a'].get('DW_AT_abstract_origin'))) or '?'
                mangled.add(callee)
                if o.nested:
                    tree.setdefault(outer[1], []).append((idepth, callee))
                elif idepth == 1:
                    res[outer[1]][(callee, idepth)] += 1
            stack.append((d['depth'], outer[1] if outer else None, idepth))
        else:
            stack.append((d['depth'], None, stack[-1][2] if stack else 0))
    names = sorted(mangled)
    dm = dict(zip(names, subprocess.run(['c++filt'], input='\n'.join(names), capture_output=True,
                                        text=True).stdout.splitlines())) if names else {}
    if not any(res.values()) and not tree:
        print(f'warning: no DW_TAG_inlined_subroutine found in {o.file} (no -g, split DWARF '
              'or nothing inlined)', file=sys.stderr)
    rx = re.compile(o.filter) if o.filter else None
    for f, c in res.items():
        fn = dm.get(f, f)
        if rx and not rx.search(fn):
            continue
        print(fn)
        if o.nested:
            for depth, callee in tree.get(f, []):
                print(f"    {'  ' * (depth - 1)}{dm.get(callee, callee)}")
            continue
        for (callee, depth), n in sorted(c.items(), key=lambda x: x[0][0]):
            print(f"    {n:3d}x {dm.get(callee, callee)}")

main()

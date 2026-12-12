#!/usr/bin/env python3
"""Per-function machine-code diff of two object files or binaries (x86-64, objdump).

Usage: fn_diff.py <a> <b> [--raw] [--filter REGEX] [--rename OLD=NEW ...]

Functions are matched by demangled name. Code addresses never count, so the
same code at another address compares equal: a call or jump keeps its target
symbol (from the relocation in .o files, where objdump alone prints the caller
itself) and, for jumps inside the function, the offset from the function start.

Default (normalized): immediates ($0x...), RIP-relative and absolute data
addresses, relocation addends, compiler-numbered labels (.LC5) and in-function
jump offsets are masked too, so a shifted __LINE__ in an assert or a moved string
literal does not count; NOP and int3 padding is dropped, because the assembler
sizes the NOPs before aligned loops by the function's address. Functions whose
bodies differ only in padding are listed as PADDING (a layout signal, not
counted as a difference).
--raw keeps immediates, addends, jump offsets and padding: "did the compiler
emit the same instructions, apart from where they were placed?"
--rename OLD=NEW rewrites OLD to NEW in B's function names before matching
(a changed parameter type otherwise shows as ONLY_A/ONLY_B).
Prints one summary line, then DIFF / PADDING / ONLY_A / ONLY_B lines with the
body sizes (instruction counts without padding). Exit 0 if nothing differs, 1 otherwise.
"""
import argparse, re, subprocess, sys

PAD = re.compile(r'^((data16|cs|ds|rex\S*)\s+)*(nop[wlq]?|xchg\s+%ax,%ax|int3)\b')
# relocation line; -C demangles the symbol, which may contain spaces
RELOC = re.compile(r'^\s*[0-9a-f]+:\s+R_X86_64_\w+\s+(.+?)([-+]0x[0-9a-f]+)?$')

def strip_pad(bodies):
    return [[i for i in b if not PAD.match(i)] for b in bodies]

def functions(path, normalize, renames=()):
    out = subprocess.run(['objdump', '-drC', '--no-show-raw-insn', path],
                         capture_output=True, text=True, check=True).stdout
    return parse(out, normalize, renames)

def parse(out, normalize, renames=()):
    """Function name -> list of normalized bodies, from `objdump -drC` text."""
    res, name, body = {}, None, []
    def close():
        if name is not None:
            res.setdefault(name, []).append(body)
    for line in out.splitlines():
        m = re.match(r'^[0-9a-f]+ <(.*)>:$', line)
        if m:
            close()
            name, body = m.group(1), []
            for old, new in renames:
                name = name.replace(old, new)
            continue
        if name is None:
            continue
        r = RELOC.match(line)
        if r and body:
            sym, addend = r.group(1), r.group(2) or ''
            if normalize:
                sym = re.sub(r'^\.L\w*?\d+$', '.L', sym)           # .LC5, .LC12: numbering only
                addend = ''
            # the printed target (layout-dependent in a .o; may hold template
            # brackets) gives way to the relocation's symbol
            body[-1] = re.sub(r' <.*>$', '', body[-1]).rstrip() + f' ->{sym}{addend}'
            continue
        if not re.match(r'^\s*[0-9a-f]+:', line):
            continue
        ins = re.sub(r'^\s*[0-9a-f]+:\s*', '', line)
        # branch/call target: '<hex> <symbol+0x..>' ends the line; the symbol may
        # contain '>' (templates): keep the symbol, keep the offset only for jumps
        # inside this function under --raw
        t = re.search(r'\b[0-9a-f]+ <(.*?)([-+]0x[0-9a-f]+)?>\s*$', ins)
        if t:
            sym, off = t.group(1), t.group(2) or ''
            inside = sym == name
            keep = off if (inside and not normalize) else ''
            ins = ins[:t.start()] + f'<{"SELF" if inside else sym}{keep}>'
        if normalize:
            ins = re.sub(r'\$0x[0-9a-f]+', '$IMM', ins)
            ins = re.sub(r'-?0x[0-9a-f]+\(%rip\)', 'RIP', ins)
            ins = re.sub(r'#.*$', '', ins)
            ins = re.sub(r'\b0x[0-9a-f]{5,}\b', 'ADDR', ins)        # absolute addresses (non-PIE)
        body.append(ins.rstrip())
    close()
    return res

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('a'); ap.add_argument('b')
    ap.add_argument('--raw', action='store_true', help='keep immediates, addends, jump offsets, padding')
    ap.add_argument('--filter', help='only functions whose name matches this regex')
    ap.add_argument('--rename', action='append', default=[], metavar='OLD=NEW')
    o = ap.parse_args()
    renames = [tuple(r.split('=', 1)) for r in o.rename]
    a = functions(o.a, not o.raw)
    b = functions(o.b, not o.raw, renames)
    if o.filter:
        rx = re.compile(o.filter)
        a = {k: v for k, v in a.items() if rx.search(k)}
        b = {k: v for k, v in b.items() if rx.search(k)}
    size = lambda bodies: sum(len(x) for x in strip_pad(bodies))
    common = a.keys() & b.keys()
    if o.raw:
        diff, padding = sorted(n for n in common if a[n] != b[n]), []
    else:
        diff = sorted(n for n in common if strip_pad(a[n]) != strip_pad(b[n]))
        padding = sorted(n for n in common if a[n] != b[n] and n not in diff)
    only_a, only_b = sorted(a.keys() - b.keys()), sorted(b.keys() - a.keys())
    mode = 'raw' if o.raw else 'normalized'
    print(f'functions {len(a)} vs {len(b)}; {mode} differing {len(diff)}; only A {len(only_a)}; '
          f'only B {len(only_b)}' + ('' if o.raw else f'; padding only {len(padding)}'))
    for n in diff:
        print(f'DIFF   {size(a[n]):6d} -> {size(b[n]):6d}  {n[:200]}')
    for n in padding:
        print(f'PADDING {size(a[n]):5d}            {n[:200]}')
    for n in only_a:
        print(f'ONLY_A {size(a[n]):6d}            {n[:200]}')
    for n in only_b:
        print(f'ONLY_B           {size(b[n]):6d}  {n[:200]}')
    sys.exit(1 if diff or only_a or only_b else 0)

if __name__ == '__main__':
    main()

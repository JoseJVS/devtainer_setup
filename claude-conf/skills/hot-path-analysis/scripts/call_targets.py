#!/usr/bin/env python3
"""List the out-of-line calls and tail jumps each function makes (x86-64 ELF).

Usage: call_targets.py <file.o|binary> [--filter REGEX] [--allow REGEX] [--all]

In an object file (.o) call targets are unresolved: plain `objdump -d` prints
`call 2b <foo+0x2b>` (the next instruction of the caller itself), which is
wrong. This script reads the relocations of `objdump -dr` for .o files and the
resolved targets for linked binaries, and attributes every call to the function
that contains it. GCC's split parts (`foo.cold`, `foo.part.0`, `foo.isra.0`,
`foo.constprop.0`, `foo.localalias`, clang's `foo.llvm.N`) and OpenMP outlined
region bodies (`foo._omp_fn.0`) are folded into their parent and tagged.

--filter REGEX  report only functions whose demangled name matches (focus points)
--allow REGEX   direct callees matching this are expected; any other direct
                callee of a filtered function is marked UNEXPECTED and the exit
                code is 1 (indirect calls and jumps are listed, not judged)
--all           also list functions that make no calls
Listed kinds: call, tailjmp (also conditional tail calls), call-indirect
(`call *%rax`, or through the GOT: then the symbol is shown), jmp-indirect
(`notrack jmp *%rax` is usually a switch jump table). A binary target with an
offset (`<sym+0x2a0>`) is a local function without a symbol and is shown as
`?sym+0x2a0`. Without a symbol table (stripped files) the output is meaningless;
the script warns.
"""
import argparse, collections, re, subprocess, sys

SPLIT = re.compile(r'(\.(cold|part\.\d+|isra\.\d+|constprop\.\d+|lto_priv\.\d+|_omp_fn\.\d+|localalias|llvm\.\d+)(\.\d+)?)+$')
RELOC = re.compile(r'^\s*[0-9a-f]+:\s+(R_X86_64_\w+)\s+(\S+?)(?:[-+]0x[0-9a-f]+)?$')
INSN = re.compile(r'^\s*[0-9a-f]+:\s+((?:(?:notrack|bnd|ds|cs|rex\S*)\s+)*)(\S+)\s*(.*)$')

def demangle(names):
    names = list(names)
    if not names:
        return {}
    out = subprocess.run(['c++filt'], input='\n'.join(names), capture_output=True, text=True).stdout
    return dict(zip(names, out.splitlines()))

def base(name):
    return SPLIT.sub('', name)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file'); ap.add_argument('--filter'); ap.add_argument('--allow')
    ap.add_argument('--all', action='store_true')
    o = ap.parse_args()
    secs = subprocess.run(['readelf', '-SW', o.file], capture_output=True, text=True).stdout
    if '.symtab' not in secs:
        print(f'warning: {o.file} has no .symtab (stripped): functions are only the dynamic '
              'symbols, so attribution is unreliable', file=sys.stderr)
    is_obj = o.file.endswith('.o')
    out = subprocess.run(['objdump', '-dr', '--no-show-raw-insn', o.file],
                         capture_output=True, text=True, check=True).stdout
    calls = collections.OrderedDict()   # mangled function -> Counter of (kind, target)
    func, pending = None, None          # pending: (kind, fallback target) awaiting a relocation
    def record(kind, tgt):
        calls[func][(kind, tgt)] += 1
    def flush():
        nonlocal pending
        if pending and func:
            kind, tgt = pending
            # no relocation: a resolved target (binary) or a jump inside the function
            if tgt and base(tgt) != base(func):
                record(kind, tgt)
            elif kind == 'call' and tgt and not is_obj:
                record(kind, tgt)          # direct recursion in a binary
        pending = None
    for line in out.splitlines():
        m = re.match(r'^[0-9a-f]+ <(.*)>:$', line)
        if m:
            flush(); func = m.group(1); calls.setdefault(func, collections.Counter())
            continue
        if func is None:
            continue
        r = RELOC.match(line)
        if r:
            if pending:
                kind, _ = pending
                sym = r.group(2)
                if sym.startswith('.text'):
                    # section-relative target: the function's own split part (.cold)
                    # or a local function; a jump there stays inside the function
                    if kind == 'call':
                        record(kind, sym + ' (local)')
                else:
                    record(kind, sym)
                pending = None
            continue
        i = INSN.match(line)
        if not i:
            continue
        flush()
        op, arg = i.group(2), i.group(3).strip()
        if op in ('call', 'callq', 'jmp', 'jmpq') or (op.startswith('j') and op not in ('jmp', 'jmpq')):
            kind = 'call' if op.startswith('call') else 'tailjmp'
            if arg.startswith('*'):
                kind = 'call-indirect' if kind == 'call' else 'jmp-indirect'
                via = re.search(r'#\s*[0-9a-f]+ <([^>]*)>', arg)        # GOT slot named by objdump
                if via:
                    record(kind, via.group(1))
                elif is_obj and '(%rip)' in arg:
                    pending = (kind, arg.split()[0])                   # GOTPCRELX relocation follows
                else:
                    record(kind, arg.split()[0])
                continue
            t = re.search(r'<(.*)>\s*$', arg)
            if not t:
                continue
            tgt = t.group(1)
            off = re.search(r'[-+]0x[0-9a-f]+$', tgt)
            sym = tgt[:off.start()] if off else tgt
            if is_obj:
                pending = (kind, '' if base(sym) == base(func) else sym)
            elif off and base(sym) != base(func):
                pending = (kind, '?' + tgt)                              # no symbol at the target
            else:
                pending = (kind, sym)
    flush()
    names = set(calls) | {t for c in calls.values() for (_, t) in c}
    dm = demangle(n for n in names if not n.startswith(('*', '?', '.')))
    merged = collections.OrderedDict()
    for f, c in calls.items():
        parent = base(f)
        tag = f' [in {f[len(parent):]}]' if parent != f else ''
        lst = merged.setdefault(parent, [])
        for (kind, t), n in c.items():
            lst.append((kind, t, tag, n))
    rx = re.compile(o.filter) if o.filter else None
    allow = re.compile(o.allow) if o.allow else None
    bad = 0
    for f, lst in merged.items():
        fname = dm.get(f, f)
        if rx and not rx.search(fname):
            continue
        if not lst and not o.all:
            continue
        print(fname)
        for kind, t, tag, n in lst:
            tname = dm.get(t, t)
            flag = ''
            if allow is not None and kind in ('call', 'tailjmp') and not allow.search(tname) \
                    and base(t) != f:
                flag, bad = '  UNEXPECTED', bad + 1
            print(f'    {n:3d}x {kind:13s} {tname}{tag}{flag}')
    sys.exit(1 if bad else 0)

main()

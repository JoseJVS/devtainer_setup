#!/usr/bin/env python3
"""Parser tests for scripts/fn_diff.py on synthetic `objdump -drC` text.

Usage: python3 tests/fn_diff_test.py   (exit 0 = all passed)

In an object file the target objdump prints for a relocated call or jump is
whatever symbol lies at the unrelocated address: it depends on the layout, not
on the code. fn_diff must replace it with the relocation's symbol, also when
that symbol (demangled) contains spaces and when the printed target contains
template brackets; a real change of the callee must still show.
"""
import importlib.util, pathlib, sys

spec = importlib.util.spec_from_file_location(
    'fn_diff', pathlib.Path(__file__).resolve().parent.parent / 'scripts' / 'fn_diff.py')
fn_diff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fn_diff)

def dump(printed, reloc):
    return f'''
0000000000000000 <f()>:
   0:\tendbr64
   4:\tmov    $0x8,%esi
   9:\tjmp    {printed}
\t\t\ta: R_X86_64_PLT32\t{reloc}-0x4
'''

CASES = [
    # (name, A, B, equal?)
    ('relocation symbol with spaces',
     dump('e <.LC724+0x2>', 'operator delete(void*, unsigned long)'),
     dump('e <.LC734+0x2>', 'operator delete(void*, unsigned long)'), True),
    ('printed target with template brackets',
     dump('e <std::vector<int, std::allocator<int> >::size() const+0x9>', 'helper(int)'),
     dump('e <std::map<int, int>::clear()+0x1d>', 'helper(int)'), True),
    ('both at once',
     dump('e <std::set<int>::find(int const&)+0x2>', 'operator delete(void*, unsigned long)'),
     dump('e <.LC9+0x2>', 'operator delete(void*, unsigned long)'), True),
    ('changed callee still differs',
     dump('e <.LC724+0x2>', 'operator delete(void*, unsigned long)'),
     dump('e <.LC724+0x2>', 'operator delete(void*)'), False),
    ('changed template callee still differs',
     dump('e <f()+0xe>', 'std::vector<int, std::allocator<int> >::size() const'),
     dump('e <f()+0xe>', 'std::vector<long, std::allocator<long> >::size() const'), False),
]

failed = 0
for normalize in (True, False):
    for name, a, b, equal in CASES:
        got = fn_diff.parse(a, normalize) == fn_diff.parse(b, normalize)
        if got != equal:
            failed += 1
            print(f'FAIL [{"normalized" if normalize else "raw"}] {name}: '
                  f'expected {"equal" if equal else "different"}')
            print('   A:', fn_diff.parse(a, normalize))
            print('   B:', fn_diff.parse(b, normalize))
print(f'{2 * len(CASES) - failed}/{2 * len(CASES)} passed')
sys.exit(1 if failed else 0)

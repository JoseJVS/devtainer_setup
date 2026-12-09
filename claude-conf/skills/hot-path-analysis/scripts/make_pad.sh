#!/bin/bash
# make_pad.sh <bytes> <out.o>: an object holding <bytes> bytes of NOPs in .text.
# Link it BEFORE the other objects (g++ pad.o main.o ... ) to shift the code in
# .text that follows it by <bytes>; builds with 0 and e.g. 64/128 bytes of
# padding separate a code change from code placement (alignment of hot loops,
# uop-cache lines, branch-predictor aliasing).
# Only .text moves: the default linker script places .text.unlikely (.cold
# parts), .text.hot and .text.startup (main) before it, so those keep their
# addresses. Use multiples of 16, since the next object's .text is usually
# 16-byte aligned (other sizes are rounded up by the linker).
# The object carries .note.GNU-stack and an x86 IBT/SHSTK property note, so the
# linked binary keeps its CET marking (-fcf-protection builds); compare padded
# builds with each other (pad 0 against pad N), not with an unpadded link.
set -euo pipefail
n=${1:?usage: make_pad.sh <bytes> <out.o>}; out=${2:?usage: make_pad.sh <bytes> <out.o>}
[[ $n =~ ^[0-9]+$ ]] || { echo "make_pad.sh: <bytes> must be a decimal number, got '$n'" >&2; exit 2; }
{
  printf '.text\n'
  [ "$n" -gt 0 ] && printf '.globl __hot_path_pad_%s\n__hot_path_pad_%s:\n.skip %s, 0x90\n' "$n" "$n" "$n"
  printf '.section .note.GNU-stack,"",@progbits\n'
  # GNU_PROPERTY_X86_FEATURE_1_AND (0xc0000002) = IBT | SHSTK (3)
  printf '.section .note.gnu.property,"a"\n.align 8\n.long 4, 16, 5\n.string "GNU"\n.long 0xc0000002, 4, 3\n.align 8\n'
} | as -o "$out" -

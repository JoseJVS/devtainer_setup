#!/bin/bash
# build.sh <out_dir>: builds the test fixtures (pinned to P-cores 0-11 so that
# -march=native resolves the same way on a hybrid CPU; adjust the core list).
# inline/: old and new count_pairs (lost unswitching, assert, fmax calls)
# tu/:     MPI + OpenMP, wrap_delta moved to another translation unit (needs mpicxx)
# layout/: identical count_pairs behind a log_config() of 8 (old) or 4 (new) printf lines:
#          a placement-only difference (about 1% more cycles for new on an Alder Lake P-core)
set -euo pipefail
O=$(realpath -m "${1:?usage: build.sh <out_dir>}"); T=$(cd "$(dirname "$0")" && pwd)
P="taskset -c ${PIN:-0-11}"; F="-std=c++20 -O3 -march=native -g"
mkdir -p "$O"
for v in old new; do
  mkdir -p "$O/inline/$v"; cp "$T/inline/$v/"* "$O/inline/$v/"
  (cd "$O/inline/$v" && $P g++ $F -c hot.cpp && $P g++ $F -c main.cpp && $P g++ hot.o main.o -o toy)
  if command -v mpicxx >/dev/null; then
    mkdir -p "$O/tu/$v"; cp "$T/tu/$v/"* "$O/tu/$v/"
    (cd "$O/tu/$v" && for s in *.cpp; do $P mpicxx $F -fopenmp -c "$s"; done && $P mpicxx $F -fopenmp *.o -o toy3)
  fi
  k=$([ $v = old ] && echo 8 || echo 4); mkdir -p "$O/layout/$v"; cp "$T/layout/geom.h" "$T/layout/main.cpp" "$O/layout/$v/"
  { echo '#include "geom.h"'; echo '#include <cstdio>'; echo 'void log_config(const Mask& m) {'
    for i in $(seq 1 $k); do echo "  std::printf(\"cfg$i %d %g\\n\", (int)m.s, m.a * $i);"; done; echo '}'
    sed -n '2,$p' "$T/layout/hot_base.cpp"; } > "$O/layout/$v/hot.cpp"
  (cd "$O/layout/$v" && $P g++ $F -c hot.cpp && $P g++ $F -c main.cpp && $P g++ main.o hot.o -o toy)
done
echo "built in $O"

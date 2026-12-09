# Hot path analysis: command reference

Companion to `SKILL.md`. Paths: `S=<this skill's directory>/scripts`. Event names below use the hybrid-CPU PMU prefix `cpu_core/` (P-cores; `cpu_atom/` for E-cores); on CPUs with one core type drop the prefix (`cycles:u`).

## Static machine code

```bash
python3 $S/call_targets.py build/foo.o --filter 'per_pair|inner_loop' --allow '^(exp|sqrt|GOMP_|omp_)'
python3 $S/fn_diff.py old/foo.o new/foo.o --filter 'per_pair'        # normalized
python3 $S/fn_diff.py old/foo.o new/foo.o --raw                      # same instructions apart from placement
python3 $S/fn_diff.py old/foo.o new/foo.o --rename 'Vec const&=Vec'   # signature changed
python3 $S/inlined_into.py old/foo.o --filter 'per_pair'          # what WAS inlined (DWARF, needs -g)
python3 $S/loop_offsets.py old/bin new/bin --filter 'per_pair'      # loop heads mod 32/64, MOVED marks
nm -C -S --size-sort foo.o | grep -E 'focus'            # body sizes, split parts
objdump -drC --no-show-raw-insn foo.o | awk '/<focus_mangled.*>:/,/^$/'      # one body
```

- **No-op refactor proof:** save every object before the change (`cp build/*.o saved/`), rebuild, then per object `cmp` (identical bytes) and, for those that differ, `fn_diff.py` (normalized). A moved `assert` shifts `__LINE__` immediates, which the normalized diff masks.
- **Inlining of a function into all callers:** no out-of-line symbol of it is called anywhere (`call_targets.py` on every object of the library without `--filter`, grep the helper).
- **Where a function is called from, including template instantiations:** in a scratch copy of the sources, mark it `[[deprecated("X")]]` and compile every TU with `-fsyntax-only`; each warning is a call site.
- **Switch lowering:** `jmp *` with a table in `.rodata` is a jump table; a compare chain is `cmp`/`j*` sequences. Adding one case can turn a chain into a table on a per-element path; an `if/else if` rewrite is often turned back into the same table, while a two-level range test of comparisons is not.
- **libm calls in hot code:** `std::fmax`/`fmin` keep NaN and signed-zero semantics and stay calls without `-ffinite-math-only -fno-signed-zeros`; a branchless `a > b ? a : b` written to reproduce glibc's result (argument order matters on ±0 ties) compiles to `maxsd`.

## Compiler decisions

```bash
# GCC: why a call was not inlined, a loop not unswitched or not vectorized
g++ <same flags> -c foo.cpp -o /dev/null -fopt-info-inline-missed=inl.txt -fopt-info-loop-missed=loop.txt -fopt-info-vec-missed=vec.txt
g++ <same flags> -c foo.cpp -o /dev/null -fdump-ipa-inline-details -dumpdir dump/   # size estimates as callees are inlined
# threshold sweep: the smallest value that inlines the helper (check with call_targets.py each time)
for v in 200 300 400 600 800; do g++ <flags> --param max-inline-insns-single=$v -c foo.cpp -o t$v.o; python3 $S/call_targets.py t$v.o --filter FOCUS --allow EXPECTED >/dev/null && echo "inlined at $v"; done
# same for --param inline-unit-growth=<percent> (budget for the whole TU)
# Clang
clang++ <flags> -c foo.cpp -o /dev/null -Rpass-missed=inline -Rpass-missed=loop-vectorize -Rpass-analysis=loop-vectorize
```

- **Rebuild flags:** copy the artifact's producer string exactly (`readelf --debug-dump=info x.o | grep -m1 DW_AT_producer`), including the `--param` values `-march=native` expanded to and every `-f` option, then compare the rebuilt object's producer string with the original. On hybrid CPUs pin the compiler (`taskset -c <P-cores>`) or the `-march=native` cache params differ per core.
- **Header swaps** for attributing a change to one header: a quoted `#include "x.h"` searches the including file's own directory before any `-I`/`-iquote`, so copy the source tree to a scratch directory and replace the header there.
- GCC limits are per TU: record the measured minimum, and recheck focus functions after compiler upgrades or after code moves between TUs. `-flto` restores cross-TU inlining but changes the comparison baseline; state it.
- `-fopt-info` messages name the function and the reason (`call is unlikely and code size would grow`, `--param max-inline-insns-single limit reached`, `function body not available`).

## Profiling (Linux perf)

```bash
lscpu -e                                   # core ids, SMT siblings (same CORE), core types (MAXMHZ differs on hybrid CPUs)
cat /sys/devices/cpu_core/cpus /sys/devices/cpu_atom/cpus 2>/dev/null   # hybrid PMUs
taskset -c 4 perf record -e cpu_core/cycles/u -c 200003 -o prof.data ./bin args   # explicit PMU, user space
perf report -i prof.data --stdio --no-children --sort sym     # flat profile by function
perf annotate -i prof.data --stdio -s '<demangled focus name>'  # hottest instructions
taskset -c 4 perf stat -r 5 -e cpu_core/instructions/u,cpu_core/cycles/u,cpu_core/branches/u,cpu_core/branch-misses/u ./bin args
taskset -c 4 perf stat -e page-faults,cpu_core/cycles/u,cpu_core/cycles/k ./bin args          # kernel share
valgrind --tool=callgrind --toggle-collect='*focus*' ./bin small_args && callgrind_annotate --inclusive=yes   # exact instruction counts
```

- **Launchers:** `perf record mpirun ...` profiles the launcher. Run one rank as a singleton (`./bin` without `mpirun` usually works for MPI programs), or profile per rank through a wrapper:
  `mpirun -np 2 --bind-to none sh -c 'exec perf record -e cpu_core/cycles/u -o prof.$OMPI_COMM_WORLD_RANK.data "$0" "$@"' ./bin args` (Slurm/MPICH: `$PMI_RANK`/`$SLURM_PROCID`).
- Inlined code is attributed to the caller; use `perf report --sort sym,srcline` or annotate to split it.
- **Skid:** a cycles sample usually lands on the instruction after the one that stalled. Attribute a hot instruction to the one before it or to the long-latency producer it waits on (a load, a reload after a call, a `div`/`sqrt`, an FMA chain), not to a distant `call` or `ret`; samples on a `ret` or `endbr64` of a small callee are mostly call/return overhead plus skid from the instruction before.
- **Per-rank counters and times without rebuilding:** `mpirun -np 2 --bind-to none sh -c 'exec perf stat -o stat.$OMPI_COMM_WORLD_RANK -e task-clock,cpu_core/cycles/u "$0" "$@"' ./bin args` (put `perf stat` inside the pinning wrapper); each file ends with the rank's `seconds time elapsed`. Compare the slowest rank, not rank 0's printout.
- **Without writing files:** `perf record ... -o - ./bin | perf report -i - --stdio`; if `perf annotate` fails on a pipe, count samples per address with `perf record -o - ... | perf script -i - -F ip | sort | uniq -c | sort -rn | head` and map them with `objdump -d`. `valgrind --massif-out-file=/dev/fd/3 ... 3>&1 1>/dev/null | ms_print /dev/stdin`.
- **Deterministic counts** (no timing noise, no building): `valgrind --tool=cachegrind --cache-sim=no --branch-sim=yes ./bin small_args` then `cg_annotate`; per-element counters divide `perf stat` totals by the element count of the run. Placement does not change retired instructions: a reproducible instruction-count difference means the code executes differently, equal counts with different cycles point to placement or the machine.
- **Foreign load:** `ps` cannot see load from outside a container or VM. Before measuring: `ps -eo pid,psr,pcpu,comm --sort=-pcpu | head`, per-CPU busy time over a few seconds (`grep '^cpu[0-9]' /proc/stat` twice, compare the non-idle columns), and during the run `task-clock` against wall time (task-clock < threads × wall means waiting or preemption). Report the cores used and their load.

## Pinning

- One busy thread per physical core; leave SMT siblings idle; do not mix P- and E-cores in one comparison (the slowest thread sets the wall time under static scheduling). A separate run on the other core type is a valid cross-check.
- When ranks × threads exceed the physical cores of one type (e.g. 8 threads, 6 P-cores), state it and pick a layout explicitly (one E-core cluster per rank, or fewer threads); keep that layout fixed for every A/B.
- OpenMP: `OMP_NUM_THREADS=4 OMP_PLACES="{0},{2},{4},{6}" OMP_PROC_BIND=close taskset -c 0,2,4,6 ./bin`. Verify once with `OMP_DISPLAY_AFFINITY=true`.
- MPI × OpenMP: `--bind-to none` plus a rank-aware wrapper; a single global `OMP_PLACES` puts every rank on the same cores. Open MPI (`$OMPI_COMM_WORLD_RANK`; Slurm `$SLURM_PROCID`, MPICH `$PMI_RANK`):
  ```bash
  # 2 ranks x 3 threads on the 6 physical P-cores of a 12-thread P-core block (siblings 1,3,5,... idle)
  OMP_NUM_THREADS=3 OMP_PROC_BIND=close mpirun -np 2 --bind-to none -x OMP_NUM_THREADS -x OMP_PROC_BIND \
    sh -c 'case $OMPI_COMM_WORLD_RANK in 0) c=0,2,4;; 1) c=6,8,10;; esac
           OMP_PLACES=$(echo $c | sed "s/\([0-9]*\)/{\1}/g") exec taskset -c $c "$0" "$@"' ./bin args
  ```
  Launcher mappings (`--map-by slot:PE=<n>:hwtcpus`) may hand out SMT siblings; check with `OMP_DISPLAY_AFFINITY=true`. MPMD syntax (`-np 1 env ... : -np 1 env ...`) crashes some launcher versions; the wrapper avoids it. Put `-x VAR` before the program.
- MPI timing: a wall time printed by rank 0 hides a slower rank; time each rank (per-rank `perf stat` above) or reduce the maximum.
- Layouts with other thread counts (2×3 against 2×4) change the work per thread: compare only B/A ratios across layouts, never absolute times.
- Single-threaded counter runs: `taskset -c <one P-core>` with `OMP_NUM_THREADS=1`.

## A/B timing

```bash
P="--metric 'wall_ms ([0-9.]+)' --prefix 'taskset -c 0,2,4,6' --env OMP_NUM_THREADS=4 --env 'OMP_PLACES={0},{2},{4},{6}'"
eval python3 $S/ab_run.py --a "'A/bin args'" --b "'A/bin args'" --out aa --rounds 8 $P   # A-vs-A: noise band
eval python3 $S/ab_run.py --a "'A/bin args'" --b "'B/bin args'" --out ab --rounds 8 $P   # the comparison
taskset -c 4 perf stat -r 5 -e cpu_core/instructions/u,cpu_core/cycles/u,cpu_core/branches/u,cpu_core/branch-misses/u A/bin args
```

The verdict compares B/A with the A-vs-A paired-ratio range; `--out -` prints without writing files.

- **Scratch builds of each side:** `git archive <commit> | tar -x -C scratch/A`, build with the same flags and the same build script, and build every driver against that tree's headers.
- **Layout controls (differences of about 5% or less):**
  ```bash
  bash $S/make_pad.sh 0 pad0.o; bash $S/make_pad.sh 128 pad128.o
  g++ <link flags> pad0.o   driver.o -L A -lfoo -o A/bin_p0     # pad first, so everything after it shifts
  g++ <link flags> pad128.o driver.o -L A -lfoo -o A/bin_p128   # same for B
  ```
  Run both pad variants of each side (ABBA over A_p0 B_p0 A_p128 B_p128), take the median per side over pads. Building the library with `-falign-functions=64` removes most of this drift for good.
- **Code placement cannot be varied without linking.** Without building, the evidence is: `fn_diff.py` (identical or PADDING), `loop_offsets.py` with samples (which hot loops moved within their 32/64-byte line, and how much of the time they hold:
  `perf record -e cpu_core/cycles/u -o X.data ./X/bin args; perf script -i X.data -F ip,sym,symoff --no-demangle > X.txt`, then `loop_offsets.py A/bin B/bin --filter FOCUS --samples A.txt --samples B.txt`), equal retired instructions, front-end counters (`cpu_core/L1-icache-load-misses/u`, `cpu_core/idq_uops_not_delivered.core/u`, `cpu_core/frontend_retired.dsb_miss/u`, DSB against MITE uops `cpu_core/idq.dsb_uops/u`, `cpu_core/idq.mite_uops/u`) and the other core type (a different front end: a sign flip there is placement). Grade the cause "placement (hypothesis)" and propose the pad builds.
- **Data placement** (not code): shift the stack by environment size (`env PAD=$(printf '%*s' N '') ./bin` for N = 0, 64, 333, 1000, 4000) and disable ASLR (`setarch -R ./bin`). A ratio that stays put across stack shifts rules out stack alignment, nothing else; a consistent same-sign bias across shifts is still an effect.
- **Noise:**
  - Report min..max per side and the A-vs-A paired-ratio range. B/A inside the band, or a paired B/A range that overlaps the band or 1, is inconclusive.
  - Run the A-vs-A and the A/B back to back; if A's median moved between them by more than the band, the machine drifted: rerun both.
  - Look at the individual runs (`DIR/runs/`, or the min..max): list outliers by value and rerun the affected comparison with 8+ rounds, cross-checks included, instead of keeping or silently dropping them.
- **Numbers in the report:** copy them from the tools' output files, not from memory.
- **Long runs:** start them in the background with a completion notice, build nothing and run no other CPU-heavy work meanwhile. Never `pkill -f` a pattern that also occurs in your own command line (it kills the calling shell); check with `pgrep -fa` first.

## Memory

```bash
valgrind --tool=massif --massif-out-file=massif.out ./bin small_args && ms_print massif.out | less   # read the snapshot marked (peak)
grep -E 'VmHWM|VmRSS' /proc/<pid>/status          # or print them from the program after each phase
/usr/bin/time -v ./bin args 2>&1 | grep 'Maximum resident'          # peak RSS
./bin args & p=$!; h=0; while v=$(awk '/VmHWM/{print $2}' /proc/$p/status 2>/dev/null) && [ -n "$v" ]; do h=$v; sleep 0.01; done; echo "VmHWM_kB $h"   # without /usr/bin/time (last value before exit)
for r in 1 2 4 8; do perf stat -x, -e page-faults,cpu_core/cycles/u,cpu_core/cycles/k ./bin <n> $r; done   # faults against repetitions
GLIBC_TUNABLES=glibc.malloc.trim_threshold=4000000000 ./bench    # confirm trim-induced page faults
```

- `ru_maxrss` read by a wrapper (Python `resource.getrusage(RUSAGE_CHILDREN)`) is at least the wrapper's own RSS: the kernel keeps the pre-exec high-water mark of the forked child. Compare with the same wrapper running `/bin/true` (about 11 MB for Python); only values clearly above it are the program's.
- `VmHWM` is the process maximum: after the first phase that sets it, later phases cannot be compared by it.
- Repeated build-and-free benchmarks page-fault again after glibc returns freed memory to the kernel (heap trim, large blocks through `mmap` above `mmap_threshold`, 128 KiB by default; freeing an mmapped block raises the threshold to that block's size, up to 32 MiB on 64-bit, so from the next repetition on such blocks come from the heap): visible as `page-faults` and `cycles:k` growing with repetitions. Run the repetition sweep at sizes whose blocks are below and above that threshold, then test `trim_threshold` and `mmap_threshold` separately with `GLIBC_TUNABLES` before blaming the code. Flat faults across repetitions are first-touch cost, not churn.
- Peak versus churn: hoisting a buffer out of a loop removes allocation churn and repeated faults; only removing or shrinking it lowers the peak. For every proposed memory fix, state the expected peak afterwards and shares of the total peak (fixed parts included), then confirm with massif.
- Without tracefs or strace, the `GLIBC_TUNABLES` A/B (faults per repetition with and without the tunable) is the evidence for allocator-induced faults.
- A dead buffer inside a live object keeps its capacity after `clear()`; release it with `std::vector<T>().swap(v)`.

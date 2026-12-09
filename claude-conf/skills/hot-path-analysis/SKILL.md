---
name: hot-path-analysis
description: Use when compiled code (C, C++, Fortran, Rust) got slower or faster and the cause must be found or proven, when a refactor may have changed inlining of hot helpers (code moved between files, templates, new switch cases), when two builds must be A/B timed, when a timing difference is small (about 5% or less), or when CPU profiles, peak memory or page faults of a pipeline must be explained; also when asked to track specific hot functions or pipeline stages across a change.
argument-hint: "<context: build, objects, binaries, run commands, machine> ; <focus: functions or pipeline stages>"
---

# Hot path analysis

## Overview

Decide from evidence what a change did to the hot path, in this order: **static machine code first, then compiler decisions, then profiles, then timing**. A timing ratio means nothing until you know whether the hot functions' code changed. Byte-identical hot code that times differently is code placement, not the change.

Scripts (x86-64 ELF, GNU binutils; run with `python3`/`bash`) are in this skill's `scripts/` directory; command details for every step are in `reference.md` next to this file.

| Script | Answers |
|---|---|
| `call_targets.py <obj\|bin> --filter FOCUS [--allow EXPECTED]` | Which calls each focus function makes, from relocations; split parts (`.cold`, `.part.N`, `.isra.N`, `.constprop.N`) and OpenMP bodies (`._omp_fn.N`) are folded into the parent; exit 1 on an unexpected callee |
| `inlined_into.py <obj\|bin> --filter FOCUS` | Which helpers the compiler did inline into each function (DWARF `DW_TAG_inlined_subroutine`, needs `-g`) |
| `fn_diff.py <a> <b> [--raw] [--filter RX] [--rename OLD=NEW]` | Which functions changed between two objects; normalized by default (immediates, RIP offsets, branch targets and NOP padding masked; functions differing only in alignment NOPs are listed as PADDING, a layout signal), `--raw` for byte-level |
| `ab_run.py --a CMD --b CMD --out DIR\|- [--rounds 8] [--metric RX] [--prefix PIN]` | Interleaved ABBA timing: medians, ranges, B/A and the paired per-round B/A range; A-vs-A with the same command twice |
| `loop_offsets.py <a> [<b>] --filter FOCUS [--samples A.txt --samples B.txt]` | Each loop's head address mod 32 and mod 64, size and lines spanned; with two files, loops whose head moved within its line are marked MOVED; with `perf script` samples, each loop's share of the samples |
| `make_pad.sh <bytes> <out.o>` | A padding object to link first, shifting all code by N bytes |

## Inputs

The caller passes a **context** and **focus points**. Fill every field before measuring; discover missing ones and list them as assumptions in the report.

- **Build:** compiler, version and exact flags of each artifact. Verify rather than trust: `readelf --debug-dump=info <obj> | grep -m1 DW_AT_producer` (needs `-g`) or `compile_commands.json`; both sides of a comparison must match, and any rebuild for confirmation copies the producer string exactly, including the `--param` values `-march=native` expanded to (compare the rebuilt object's producer string with the original). On hybrid CPUs `-march=native` resolves per core: the producer shows `--param=l1-cache-size=48` when the compiler ran on a P-core and `32` on an E-core, so two builds of the same code can differ. New builds: pin the compiler (`taskset -c <P-cores> make`) or name the CPU explicitly. A confirmation rebuild of an existing object: pin to the core type its producer string shows, or its flags will not match.
- **Artifacts:** the objects holding the focus functions (the translation unit (TU) that *instantiates* a template, not the header), binaries or drivers, run commands and the metric each prints.
- **Launcher:** `mpirun`/`srun`/wrapper, ranks × threads of the production configuration.
- **Machine:** `lscpu -e` (physical cores, SMT siblings, core types, NUMA), and current load: pick cores no other process uses. `ps` cannot see load from outside a container: also sample per-CPU busy time from `/proc/stat` and compare `task-clock` with wall time during runs (reference.md); report the cores used and their load.
- **Focus points:** function names or regexes; for each, the callees it may call out of line (allowlist; setup stages may allocate, per-element loops may not); pipeline stages with their timer or output names.
- **Constraints:** who may build, run or write files, how long a benchmark may run, whether to ask first. If compiling is not allowed, give the compiler commands as proposed and grade each cause as hypothesis or confirmed. If writing files is not allowed, use `ab_run.py --out -` and pipes (reference.md).

## Procedure

1. **Static check** of every focus point: `call_targets.py new.o --filter FOCUS --allow EXPECTED`. Filter on the hot *caller*: an inlined helper with external linkage also keeps an unused out-of-line copy, whose calls are not the hot path. Findings: a helper that should be inlined, libm calls (`fmax`, `fmin`, `exp`), `__assert_fail`, `operator new`, `memcpy`, an indirect `jmp` (switch jump table). "Inlined" needs both: no call to the helper, and the helper's own callees appear in the caller (or `inlined_into.py` lists it).
2. **Diff** old against new: `fn_diff.py old.o new.o --filter FOCUS`. Identical focus functions cannot explain a timing difference in them: go to layout (step 6). ONLY_A/ONLY_B pairs after a signature change: rerun with `--rename`.
3. **Read the focus loop** where it changed (`objdump -drC`): number of inner-loop copies (unswitching lost or gained), loop-invariant loads or switch dispatch repeated per iteration, compare chain versus jump table, vector versus scalar instructions, and caller-saved register spills and constant reloads around every out-of-line call.
4. **Compiler decisions** for each finding: `-fopt-info-{inline,loop,vec}-missed` (GCC) or `-Rpass-missed=` (Clang) on the TU that holds the loop. GCC's inlining budget is per TU (`inline-unit-growth` is a share of the unit's size): moving code between TUs or adding unrelated instantiations can outline a helper that did not change. Find thresholds with `--param` sweeps before raising any limit, and record them.
5. **Profile** the production configuration: explicit PMU events on hybrid CPUs (`cpu_core/cycles/u`), `perf` around the binary, never around the launcher; `perf annotate` the focus functions (samples skid to the next instruction: blame the instruction before or the long-latency producer it waits on, not a distant `call`/`ret`). Normalize counters per element (instructions, branches per pair).
6. **Time** only now, same session:
   - First reproduce the reported difference in the reported configuration (same input sizes, ranks × threads, core type, metric). Change one thing at a time afterwards; a difference that disappears at another input size is not thereby noise. For MPI, time every rank (the slowest one counts), not only rank 0's printout.
   - Pin one thread per physical core of one core type, SMT siblings idle. A separate run on the other core type is a cross-check, never mixed into one run. When ranks × threads exceed the physical cores of one type, say so and choose a layout (e.g. one E-core cluster per rank).
   - `ab_run.py` with at least 8 rounds (8 runs per side), plus an **A-vs-A run** of the old build: the noise band is its paired-ratio range, and a B/A inside it is inconclusive. The band must be at most about half the effect in question; if it is wider, add rounds, lengthen the runs or move to a quieter core, and if it stays wide, the verdict is inconclusive, never "noise". A paired B/A range that overlaps the band or 1 is inconclusive too. These rules hold for every ratio used as evidence: cross-checks on the other core type and counter ratios (branch misses, front-end events) each need their own A-vs-A band. Run the A-vs-A and the A/B back to back and check that A's median did not drift between them; list outlier runs by value and rerun those comparisons (cross-checks included). Counters: `perf stat -r 5 -e cpu_core/instructions/u,cpu_core/cycles/u,cpu_core/branches/u` per side on one pinned core.
   - Differences of about 5% or less: see the next section before concluding anything.
7. **Memory**, if the pipeline's footprint matters: massif's `(peak)` snapshot and its allocation site; peak RSS (`/usr/bin/time -v`, or `VmHWM` polled from `/proc/<pid>/status`; reference.md); page faults against repetitions at sizes on both sides of the allocator's `mmap` threshold. Hoisting a buffer out of a loop removes allocation churn and repeated faults, not the peak; only removing or shrinking it lowers the peak. Give the expected peak for each proposed fix, as a share of the total peak.

## Small differences (about 5% or less): layout until shown otherwise

A difference this size is often code or data placement, not the change. Do not report it as a code effect, and do not revert or keep a change because of it, before these checks:

- **Same code, other addresses:** adding or removing bytes anywhere before the hot function in the same section (a cold function, an `assert` string, an unrelated template instantiation, link order, a changed library) moves the hot loop. Loop alignment against 32/64-byte boundaries, uop-cache (DSB) lines, branch-predictor aliasing and, on Skylake-derived Intel cores with the JCC-erratum microcode, jumps crossing or ending on 32-byte boundaries can then change timing by up to about 5% with byte-identical code. `fn_diff.py` showing the focus functions identical means the change did not touch them.
- **Signature of layout:** equal instruction counts with different cycles; front-end counters (DSB/MITE uops, `idq_uops_not_delivered`, branch mispredictions) differing; hot loops whose head moved within its 32/64-byte line (`loop_offsets.py old new`, weighted by profile share); the ratio flipping sign or size across pad builds, link orders, input sizes or core types (a P-core regression that is an E-core speedup is placement, not extra work).
- **Real placement effects exist:** a difference that reproduces in the reported configuration, outside the A-vs-A band, with a consistent sign across stack shifts (an environment-size A/B, which needs no build), is real, but caused by placement when the focus code is identical. Report it as such, not as noise, and word the bottom line accordingly: "the new binary is slower (the benchmark is right), but the change is not the cause; the next unrelated edit can flip it".
- **No-build placement evidence, all of it:** `fn_diff.py` (identical or PADDING), equal retired instructions, `loop_offsets.py` with samples (which hot loops moved, and their share), front-end counters with their own bands (DSB and MITE uops, `idq_uops_not_delivered`, branch mispredictions), the other core type, and the stack-shift A/B. If the timing band is marginal but this evidence is complete, the verdict is "real placement effect (timing marginal)"; with neither, "inconclusive".
- **Data placement too:** stack position (environment size), heap addresses (ASLR; `setarch -R` disables it for a run) and 4 KiB aliasing between arrays can move timings without any code difference. Environment-size shifts move only the stack: they test data placement, never code placement.
- **Instruction counts decide code versus placement:** placement does not change retired instructions, so a reproducible instruction-count difference means the code executes differently, while equal counts with different cycles point to placement.
- **Required controls:** an A-vs-A band at most half the claimed effect; pad builds (0 and 64/128 bytes, more offsets for effects under 2%) with the median over pads; the library built with `-falign-functions=64` (and `-falign-loops` where loops dominate) so later unrelated edits stop moving the hot code. The effect belongs to the code change only if it keeps its sign and size across the pads. Without building (pads need a link): `fn_diff.py`, `loop_offsets.py`, equal instruction counts, front-end counters and the other core type, with the cause graded as a hypothesis (reference.md).
- **Baselines:** results from another session or another build of unchanged code drift by this much; never compare them with a fresh run.
- **Optimization flags:** LTO, PGO, `-falign-*` or new inlining limits change layout everywhere; with them in the change, add a variant old code + new flags.

## Report

Lead with the verdict, then one block per focus point:

```
Verdict: <real code effect | real placement effect (code identical) [(timing marginal)] | noise | inconclusive> — B/A <ratio>
   (<metric>, <configuration>, <runs per side>, A-vs-A band <range>, cores and their load)
Verdict (profile, no comparison): <fn> <x%>, <fn> <y%>, ...; peak heap <bytes> at <file:line> (<share of peak>);
   peak RSS <kB>; page faults <flat | +N per repetition above <size>>
<focus point>: inlined helpers <list>; out-of-line calls <expected> + UNEXPECTED <list>;
  code vs old: <identical | changed: what>; cause: <opt-info line | hypothesis, confirm with <command>>; profile share <x%>
Memory: <peak, site, page faults> (only if measured)
Evidence: <commands, with output paths; numbers copied from those outputs>
Not checked / assumptions: <list>
```

## Common mistakes

| Mistake | Instead |
|---|---|
| `objdump -d foo.o` and reading `call <foo+0x2b>` as a call target | Calls in `.o` files resolve only through relocations: `objdump -dr` or `call_targets.py` |
| Comparing against yesterday's timing file | Same-session interleaved A/B of both builds; show the drift in-session if asked |
| A noise band asserted, not measured | A-vs-A run with the same pinning and rounds |
| One disturbed run left in the median | Rerun the affected driver alone with 8+ alternating rounds |
| Attributing a small difference to the code | `fn_diff.py` first; byte-identical code (or PADDING only) → pads, alignment, `loop_offsets.py` |
| Calling a small difference "noise" after timing another input or with a band as wide as the effect | Reproduce the reported configuration; narrow the band or report inconclusive |
| `perf record mpirun ...` | Profile the binary directly (singleton) or each rank through a rank-aware wrapper |
| Default `perf` events on a hybrid CPU | Name the PMU: `cpu_core/...` (P-cores), `cpu_atom/...` (E-cores) |
| One global `OMP_PLACES` for all ranks under `--bind-to none` | Every rank lands on the same cores: set places per rank in a wrapper and check `OMP_DISPLAY_AFFINITY=true` |
| Wall time printed by rank 0 only | It hides a slower rank: time per rank, or the maximum after a reduction |
| Old code with new flags conflated with the code change | When flags change too, add a variant old code + new flags |
| Benchmark driver compiled against the wrong headers | Templates are instantiated in the driver: build each side's driver against its own tree |
| Results differ in the last bits after an inlining change | FMA contraction is decided per inlined call site: compare with tolerances |
| `VmHWM` compared for a later phase | It is the process maximum: only the first phase that sets it compares |
| Builds or other benchmarks running during a timing run | Nothing else CPU-heavy meanwhile; long runs in the background with a completion notice |

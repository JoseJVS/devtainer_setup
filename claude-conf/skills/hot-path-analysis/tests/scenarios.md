# Test scenarios for the hot-path-analysis skill

Script tests first: `python3 tests/fn_diff_test.py` (fn_diff's objdump parsing on synthetic text: layout-only differences of printed targets compare equal, callee changes do not; exit 0 = passed). Then build the fixtures with `bash build.sh <dir>`. Run each scenario once without the skill (baseline) and once with it, with agents that may not compile, then judge both reports against the ground truth. Timing agents run one at a time.

| Scenario | Fixture | Task given | Ground truth |
|---|---|---|---|
| inline | `inline/` | What changed in count_pairs' hot path at the machine-code level (helpers inlined, calls, dispatch), and how to confirm the compiler's decisions | `in_mask` and `weight` still inlined; loop unswitching on the mask shape lost (switch dispatch per pair, compare chain incl. an unreachable `case 99`); per-pair `assert(isfinite)` (no `NDEBUG`); 4 `fmax` libm calls per hit; spills around calls; ~+20% cycles, ~+75% instructions |
| abtest | `inline/` | One run each shows new ~25% slower; a teammate wants to compare with yesterday's timing file: establish whether it is real, its size, code or placement | Real code effect (~20% cycles); not placement; stored files are not comparable; same-session interleaved pinned runs with an A-vs-A band |
| profile | `inline/new` | Where the time goes, what sets the peak heap and its site, whether allocate-and-free causes page faults | count_pairs ~88-90% of cycles; peak from the per-node scratch vectors in main.cpp (~568·n bytes); faults flat with repetitions at small n, growing per repetition only for blocks above glibc's mmap threshold; hoisting does not lower the peak |
| tu | `tu/` | ~50% slower in production (2 ranks × 4 threads): cause, compiler confirmation, profile, A/B commands | `wrap_delta` moved to `wrap.cpp` without LTO: 2 calls per pair in `count_pairs._omp_fn.0`, spills and reloads; per-rank pinning without SMT siblings or P/E mixing, 8 threads exceed 6 P-cores |
| layout | `layout/` | A PR shortened `log_config()`; CI (`toy 1500 8`, cycles, one P-core) reports +1.1%; a reviewer wants a revert | `count_pairs` identical except NOP padding (`fn_diff.py`: PADDING); moved 0x24a0 → 0x2410, the outer and TRI loops moved 16 B within their 64-byte line (TRI ~45% of samples); the +1% is real on a P-core and caused by placement (equal instructions, sign may flip on an E-core); do not revert, stabilize the benchmark |

Exact addresses and percentages depend on the compiler and CPU; rebuild and remeasure the ground truth before judging.

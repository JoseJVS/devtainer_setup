# NEST GPU

NEST GPU is a CUDA + MPI library for simulating large-scale spiking neural networks, usable from Python, C++ and C. Its Python interface mirrors the NEST simulator (dictionaries for neuron/connection/synapse properties). User docs: <https://nest-gpu.readthedocs.io>.

The branch (`sapi-update`) focuses on **SAPI**, the Spatial API in `/work/sapi-update/nest-gpu/sapi/`: a pure C++20 (no CUDA) library for distributed spatial node placement and spatially-masked connection generation across MPI ranks and OpenMP threads.

## Directory hierarchy

- Project root: `/work/sapi-update`
- NEST GPU repository: `/work/sapi-update/nest-gpu`
- Python venv: `/work/sapi-update/venv-ngpu`
- Project documentation: `/work/sapi-update/documentation`
- Build directory: `/work/sapi-update/build`

## Commands

- Load Python venv: ```source /work/sapi-update/venv-ngpu/bin/activate```
- Configure CMake: ```cmake -S /work/sapi-update/nest-gpu -B /work/sapi-update/build -Dwith-cpp-tests=ON```
- Build: ```cmake --build /work/sapi-update/build -j```
- Install: ```cmake --install /work/sapi-update/build```
- Run C++ SAPI tests: ```cd /work/sapi-update/build && make sapicheck```

## Compilation

- Load the venv first, then build and install after every change to the repository; configure only on first use and after CMake-file, branch or new-source changes, each time with a clean build directory.
- A new `sapi/*.cpp` or `*.h` must be added to `sapi_kernel_sources` in `sapi/CMakeLists.txt` (headers are installed from it; then clean rebuild).

## Tests

- C++ tests (`testsuite/sapi/*.cpp`): `make sapicheck` runs the installed copies in `build/tests/sapi/` (MPI tests with several process counts); exit 0 = all passed. Always build **and** install first, or it reports stale results.
- Python tests: `mpirun -np N python python/tests/sapi_tests/sapi_test.py` with N = 1 and 2 (venv loaded, build and install done since the last change); exit 0 = success.
- New tests: add the source to `sapi_tests_sources` in `testsuite/sapi/CMakeLists.txt`, MPI tests also to `multi_processing_tests`, tests with deliberately oversized inputs also to `memory_capped_tests`; shared headers go in `sapi_tests_helper_headers`. Changing that CMake file means a clean rebuild.
- FMA contraction (`-ffp-contract=fast`; `off` measured 3–8% slower, not used): one expression can round differently at different inlined call sites, or after a refactor of nearby code. Tests comparing recomputed values use tolerances scaled to the geometry, not exact or absolute `almost_equal`. If a refactor changes the fingerprint in the last bits, dump intermediate data bit for bit in a scratch program to localize it before re-baselining.
- Geometry tests: `geometry_test_helpers.h` holds the reference polygons and samplers, and `exact_geometry_test.cpp` checks the mask/tile filters against an independent oracle (`geometry_oracle.h` for the generic part, `geometry2d_oracle.h` for 2D; `exact_geometry3d_test.cpp` with `geometry3d_oracle.h` for 3D, every 3D filter tight). Any change to `tile_overlap`, `tiles_within_mask_range` or `overlap_with_tile_surface` must keep both passing; the 2D gap checks (`EXACT_NONCIRCULAR_B1/B2`) are on.
- Test-only checks that must also hold under NDEBUG use a `require()` helper, not `assert`.
- Test diagnostics go to stderr: `require` aborts before buffered stdout is flushed.
- CAPI views: `NodesViewStruct::coordinates_` is stored per dimension (every x, then every y, …); `PositionViewStruct::coord_count_` counts values, not points.
- Including `grid_generation.h` in a test needs `bounding_box.h` included first.
- Run new or memory-heavy tests one at a time under `ulimit -v` (e.g. 4 GB per process) before the full `make sapicheck`; unbounded runs have exhausted the machine's memory.
- `capi_error_handling_test` hardcodes each registry's names list in its expected messages; registering a new mask, grid functor, etc. means updating that string.
- `exact_geometry_test`'s `conservative_*` references copy single filter stages; moving a test between stages (e.g. into the per-shape surface test) needs those references updated, even when results are bit-identical.
- Agent-written tests are never compiled by the agent: expect a fix-up round, and check coverage thresholds and test premises (e.g. "push past contact ⇒ overlap" is false for flat sets) against an independent oracle before trusting a failure.
- A new regression test must fail on the old code: compile it in the scratchpad against a `git archive HEAD sapi` tree's `libsapi_kernel.a` (library flags) and run it there, with `-DNDEBUG` to get past asserts.
- Test geometry: `Tile(shape, center, {side}, {angle})` takes real degrees (`space_t`, exact rotations at exact multiples of 90), turned clockwise, and needs side² > `SP_EPSILON`. Parallelogram/parallelepiped mask params are half-edges e0, e1(, e2) (corners anchor ± e0 ± e1 (± e2); edges 2e0, 2e1 from the corner anchor − (e0 + e1)); triangular params are the edge vectors from the anchor vertex.

## Formatting

- Format after every edit, before building: `pre-commit run --all-files` in the repository (venv loaded; runs `clang-format`, `ruff format` and the extra hooks; configs in the nest-gpu root). It only checks files git knows: `git add -N <new files>` first. No linting required.

## Architecture

Build targets and how they layer:

```text
pythonlib/ (ctypes)  ──►  libnestgpu.so  (nestgpu/nestgpu_C.cpp: flat C API)
                              ├── nestgpu_kernel  (src/: CUDA simulator core)
                              └── sapi_kernel     (sapi/: C++ spatial API, static)
```

- **`src/`**: the GPU simulator. Neuron models (`aeif_*`, `iaf_*`, `izhikevich*`, each `.cu` + `.h` + often `_kernel.h`/`_rk5.h` for the RK5 adaptive solver), connection storage (`conn12b`/`conn16b`, `connect*.cu`, `remote_connect*`), spike buffers, and the `NESTGPU` class in `nestgpu.h/.cu`.
- **`nestgpu/nestgpu_C.cpp`**: the C ABI that wraps both `NESTGPU` and SAPI. It holds a single static `sapi::CAPI capi` and translates SAPI results into simulator node/connection creation. Errors cross the boundary through `propagate_error.h` macros, not exceptions.
- **`pythonlib/`**: installed as the `nestgpu` Python package. `nestgpu_api.py` loads `libnestgpu.so` with `ctypes.CDLL` and exposes the NEST-like API. `ll_sapi.py` holds the ctypes struct and type mirrors of SAPI types. **The ctypes aliases there (`vp_t`, `nix_t`, `space_t`, …) must stay in sync with the typedefs in `sapi/sapi_config.h`, and ctypes `Structure`s with the C++ structs in `sapi/api_containers.h`.**

### SAPI (`sapi/`)

Everything is in `namespace sapi`, mostly header-only templates over a coordinate type `CoordT`. Tiles, grids and masks exist in 2D and 3D (`*2d_*`/`*3d_*`, generic mask queries in `mask_query_geometry.h`). The CAPI builds a `SpatialManager<Coord3D>` for 3D grids and the 3D pipeline runs end to end (`bench3d --check` matches a brute force); the 3D manager test suite and the Python interface are still to come (Q8.10).

- **Entry points**: `c_api.h/.cpp` (`CAPI`) is the boundary object. It owns the rank/thread/RNG configuration, garbage collectors (`garbage_collector.h`) for arrays handed out to C/Python, and a `BaseSpatialManager*`. `spatial_manager.h` declares `BaseSpatialManager` (virtual interface) and `SpatialManager<CoordT>`, which orchestrate the pipeline.
- **Pipeline**: a tile grid is generated (`grid_generation.h`, `tile*`, `gf*` = grid functor geometry and creators) and tiles are assigned to owning ranks. Then nodes are generated or inserted into tiles (`node_creation.h`, `node_insertion.h`, `node_distribution`, `node_slicing`). Connections are computed using masks (`mask*.h`, `mask_tile_processing.h`, `mask_node_processing.h`) and connection rules/generators (`connection_rules.h`, `connection_generator.h`, `cg_creators`). Results are exchanged across ranks in `spatial_communication.h`, in particular MPI messages are composed in `payload_preparation.h`. Connection data is prepared and stored in structures defined in `connection_containers.*`.
- **Plugin-style creators**: masks, grid functors, numeric functors (`nf_*`), connection generators (`cg_*`) and RNGs (`rng_*`) are registered by string name in a templated `CreatorRegistry` (`creator_registry.h`) and built from parameter structs (`MPStruct`, `GPStruct`, `CPStruct`). Adding a new kind means adding a creator and registering its name. Parameter names are exposed to Python via `get_parameter_names()`.
- **Determinism**: RNG streams are seeded per rank/thread/parity from constants in `sapi_config.h` (`random_manager.*`). Results must be identical for the same number of MPI processes and OpenMP threads per process, which `repeatability_test` checks for repeated construction within one run. Reproducibility across different process or thread counts is not supported yet. Only the multiset of connections is reproducible, not their order. Preserve this when changing generation order or RNG consumption.
- **Edge wrap** stores no image tiles: `TilePosition::image_displacements_` (slot 0 the identity) and, per connection call, `shifted_blueprints_` (the blueprint moved by −k, built under `image_lock_`, cleared after `compute_distributed_tile_overlap`'s taskgroup). B0 + k − A − anchor = B0 − A − (anchor − k); `shifted_blueprint_test` checks the equivalence.
- **Parallelism**: MPI code is guarded by `HAVE_MPI` (from the generated `libnestutil/config.h`). OpenMP uses `taskloop` with `num_tasks(strict: …)`. Per-thread data uses `thread_aligned_array.h` to avoid false sharing.
- Signed/unsigned and width choices in `sapi_config.h` typedefs are deliberate (see the comments there). Avoid narrowing conversions, which recent commits have been removing.

## SAPI code rules

- No `throw`, `try` or `catch` inside OpenMP regions. Validate inputs before the region, in the function that uses them, with data every rank holds, so all ranks throw the same `std::invalid_argument`. Inside regions only `assert` conditions that were validated up front.
- Check each input once, where it is used; the manager does not repeat checks of the modules it forwards to.
- Prefer named free functions over lambdas that hold logic; keep lambdas for short predicates and one-line forwarders (e.g. `dispatch_bools`).
- Only `sapi/` and `testsuite/sapi/` change for SAPI work (besides the records in `documentation/`); existing test files change only when asked.
- Dimension layering: generic files (no `2d`/`3d` in the name) hold only the dimension-agnostic interface, the shared object definitions and plain dispatch (`if constexpr` on `CoordT`, `switch` on shape). Dimension-specific logic goes in `*2d_*` files (later `*3d_*`). `coordinates.h`/`coordinate_geometry.*` may hold both 2D and 3D primitives, which generic code reaches only through the `Coordinate` concept; `mask_query_geometry.h` holds the generic mask queries, which call the 2D/3D primitive overloads (`layer_check.sh` skips it). `enum_store.h` is the free-standing enum header. `layer_check.sh` (see Verification) must report 0 leaks.
- Generic `Mask` tests assume neither convexity nor an anchor inside the mask; tests that depend on a shape property live in the per-shape functions behind the `mask_geometry.h` dispatchers. The convex shapes contain their `anchor_`, which their per-shape tests rely on (first accept: `anchor_in_tile`); the shells (annulus, spherical shell) are centered on their anchor and start with their hole reject instead. The per-pair `coord_in_mask` dispatchers switch over the convex shapes only and forward `default` to `coord_in_nonconvex_mask` (a fifth case makes GCC emit a jump table: +2.1% geomean on the per-pair scenarios with layout controlled, re-checked 2026-11-29; an explicit if/else-if chain is turned back into the same jump table, and a two-level range tree of comparisons measured neutral). `bounding_disk_` is centered on the shape, so for triangles it is not centered on the anchor, which is a vertex.
- The per-pair image-displacement loop (minimal displacement over the used images, node test inlined) is written out where the pairs are iterated: in the probabilistic `compute_minimal_displacement` and in `generate_fixed_number_connections` (`connection_rules.h`), not in a per-pair helper. A helper stays inlined only under GCC's single-function inlining limit, which small node-test changes crossed (30–60% slower when it was not, measured 2026-11-25/26; still 24% slower with `-falign-functions=64`, 2026-11-29). Per-pair changes still need the same-session A/B (`run_bench.sh` covers circle/ellipse/annulus with Bernoulli and Poisson only: also bench parallelogram/triangle masks and fixed-number rules with `shape_bench.cpp`, grid shapes with `grid_bench.cpp`, when they are affected); avoid compiler attributes.
- Style, control flow: switch ladders on a bit-keyed integer (as in `displacement_in_ellipsoid`) over if chains; early returns that skip further computation are the exception. typedefs/`using` at the top of the file (an alias may follow a struct of the same header it uses).
- Style, parameters: pass by value only trivially copyable types < 128 bits (`Coord2D` is 128 bits: `const&`; dynamic `std::span`: `const&`); make unmodified parameters `const`; RNG engines that get called are never `const`.
- Style, locals and helpers: no locals that only alias available objects (dereferenced pointers and variable-index elements are fine). Fold a single-use helper into its caller only if it does simple reads or arithmetic (helpers keeping a switch case simple stay). `inline` only on simple functions (no loops, few locals), except hot-path functions that rely on inlining; other non-template non-simple functions leave headers for a `.cpp`.
- Correctness fixes are tried even on hot paths, then benchmarked (same-session A/B); keep them only if the correctness gain outweighs the slowdown, otherwise revert and document the limit at the code location.
- Before adding a function similar to an existing one, ask: prefer generalizing or merging it (bit changes are fine if results stay correct); existing look-alikes are merged when it costs no measurable performance.
- Common operations across functions should be refactored out into free-standing helper functions (except single-use simple helpers, see Style, and the per-pair loop).
- Tile vertices/helpers and mask helpers are `InplaceVector`s (`TileVertices`/`TileHelperVectors`/`TileHelperScalars`, `MaskHelperVectors`/`MaskHelperScalars` in `sapi_forward_declarations.h`); functions take them by `const&` to read and `&` to write, not as spans. Spans stay for sub-ranges (`CellEdges`) and for generic primitives that take any range.
- `InplaceVector::operator[]` is unchecked: each function asserts each indexed vector's size once (largest index used; none for loops bounded by `size()` or vectors filled in the same function), on per-pair paths after the prefilter (an assert before the annulus's outer test cost 1%). Pass contiguous sub-ranges as fixed-size spans instead of copying; keep separate arguments when some callers' elements are not contiguous.
- `std::fmax`/`std::fmin` compile to libm calls: use `fmax_inline`/`fmin_inline` (`numerics.h`; glibc's results bit for bit, so argument order matters on ±0 ties).
- Tile disks are `max_distance2` over the tile's rounded vertices, never derived from a parent, a side length or one vertex: a rounded vertex then fails `coord_in_tile`'s radius test, and root tiles have no fallback (doxygen note 28). Nonzero `CircumscribedRadius` values go through `set_radius2`/`construct_circumscribed_radius`, which keep `radius_`; `tile_disk_cover_test` and `stored_radius_test` guard both.
- Rotations turn clockwise everywhere: `rotate_displacement` places a body (2D: R(−α); 3D: Rᵀ with `Rotation3D` rows of R = Rz·Ry·Rx), and `inverse_rotate_displacement` maps into its frame. Tiles, grids and the ellipse store the (cos, sin) of +angle; `create_angular_offset` is exact at multiples of 90°.

## Verification and planning

- Restart point: the newest dated `##` section of `/work/sapi-update/documentation/progress.md` (status, next step, current fingerprint baseline; plan in `sapi_improvement_plan.md`).
- Tools in `/work/sapi-update/documentation/tools` (see its README): `fndiff.py <a.o> <b.o>` (per-function disassembly diff, addresses stripped: which functions a change recompiled), `conversion_ratchet.sh check ../baseline/q0_conversion_warnings.txt` (no new conversion warnings), `link_check.sh`, `run_fingerprint.sh` + `compare_fingerprint.sh` (output must stay identical unless a change intends otherwise), `layer_check.sh` (no dimension leaks), `sapi_geometry_check`/`sapi_geometry_e2e` (geometry filters), `run_bench.sh` (A/B benchmarks; binds each rank to its own hardware threads, flags in the script), `shape_bench.cpp`/`grid_bench.cpp`/`split_bench.cpp`/`stress_bench.cpp`/`bench3d.cpp` (polygon-mask and fixed-rule, grid-shape, tree-construction, mask-stress drivers; 3D driver with `--check`, a brute force against all node pairs, and `GRID_ONLY=1` for heap profiles), `build_ab_lib.sh` (scratch A/B library), `ab_run.sh` (A/B runner).
- The tools (`sapi_fingerprint`, `sapi_geometry_check`, `sapi_geometry_e2e`) link `libsapi_kernel.a` statically: run `build_tools.sh` after every library build (after install), or the fingerprint silently checks the old code and reports "identical".
- `run_fingerprint.sh <dir> <label>`, then `compare_fingerprint.sh <dirA> <labelA> <dirB> <labelB>` (e.g. `../baseline q8_3m_fingerprint ../baseline step3_fingerprint`); `layer_check.sh check ../baseline/q7_16_layer_leaks.txt` (run from `documentation/tools`). Baseline labels end in `_fingerprint` (e.g. `q8_2_fingerprint`), which `compare_fingerprint.sh` expects. Files with more than one rank hold per-rank sections, so new scenarios land mid-file: compare with the new scenario's lines filtered out (`grep -v <name>`).
- Hot-path changes (mask dispatch, per-pair code) need a same-session A/B, not a comparison with an old baseline file (drift reaches ±5%). Build each tree in the scratchpad: `git archive <commit> sapi`, then `build_ab_lib.sh <dir>` (the `sapi_kernel` flags, including `-falign-functions=64`); compile every driver (`sapi_fingerprint`, `shape_bench`, `grid_bench`, `stress_bench`, `bench3d` with `-I testsuite/sapi`, `split_bench`) with the same flags against that tree's own `sapi/` headers (the templates are instantiated in the driver), plus `_p0`/`_p128` pad builds of `bench3d`, `shape_bench` and `stress_bench`, into one bin dir per tree, then run `ab_run.sh` (alternating A B B A). `run_bench.sh` + `bench_summary.py` remain for the older circle/ellipse/annulus-only runs.
- Before timing, diff the per-pair functions with `fndiff.py`: byte-identical code that times differently is layout, not the change. `sapi_kernel` is built with `-falign-functions=64` because without it a few bytes changed anywhere in `c_api.o` (even a cold `assert`) moved the loops by up to 5% (2026-11-29); scratch builds without the flag measure layout again. For differences of 5% or less, also relink with 0/128-byte pad objects before the driver object (`asm volatile(".skip N - 1, 0x90")`); they vary page offsets only. Compare medians over the pads.
- A/B on this hybrid CPU: whole P-cores only, one thread each (`OMP_NUM_THREADS=4 OMP_PLACES="{0},{2},{4},{6}" OMP_PROC_BIND=close`, `mpirun --bind-to none -np 1 [-x VAR] taskset -c 0,2,4,6 <bin>`; `-x` goes before `taskset`); E-cores 12–19 and the SMT siblings stay idle. `perf stat -e instructions:u,cycles:u` single-threaded on CPU 4 for counts.
- Default A/B (user, 2026-12-01): `ab_run.sh <A_bin> <B_bin> <out>` with every driver, 4 alternating rounds, `perf stat` once per side, 2 pad rounds (about 30 min); ask the user before starting it. With 2 samples per side one disturbed run moves the median: rerun the affected driver alone (8 alternating runs) before concluding.
- `fndiff.py` matches functions by exact name: a signature change lists them as ONLY_A/ONLY_B. Compare their bodies with the changed type normalized in the names (also mask `assert` line constants and branch targets).
- Per-pair inlining check: list call targets with `objdump -dr` (relocations name the callee; plain `-d` on a `.o` shows wrong symbols), and compare branch-normalized bodies; GCC's unit-wide `inline-unit-growth` limit can outline `almost_equal` (the `leq_test` fallback) in some loop variants after unrelated changes.
- Listing all call sites of a function (including template instantiations): mark it `[[deprecated("X")]]` in a scratch copy of `sapi/` and compile `sapi/*.cpp` and `testsuite/sapi/*.cpp` with `-fsyntax-only`.
- `sapi_geometry_e2e <threads> [--quick]` needs the thread count (exit 2 = usage).
- Splitting work into several commits: build each intermediate tree alone in the scratchpad (`git archive HEAD` plus the files of that commit, fresh `cmake -Dwith-cpp-tests=ON` build, copy `build/testsuite/sapi/*_test` to `build/tests/sapi/`, run its `run_tests.sh`), fingerprint it with `sapi_fingerprint` linked to that build, and stage a partial file with `git update-index --cacheinfo` from the verified copy.
- 3D additions (Q8-3D): first diff the 2D functions with `fndiff.py` (normalized as above, `c_api.o` and every object holding 2D code); byte-identical 2D code needs only the new 3D tests and benchmarks. Also run sapicheck, the fingerprint and (per-pair functions) an A/B when 2D code changed: inlining or cloning moved (unit-wide limits), shared generic code or structs changed, enumerators were renumbered (append new names), a 2D switch gained cases, or registries and name lists grew (`capi_error_handling_test`, Python name lists).
- When a change also changes build flags, add a variant with the old code and the new flags, so code and flag effects get separate ratios.
- Scratch rebuilds: use fresh directories or `rm -rf "${D:?}"` (the safety check blocks `rm -rf $VAR`).
- Profiling: `perf record -e cycles:u` then `perf report --sort sym`, on `sapi_fingerprint` run directly (MPI singleton; under `mpirun` it profiles the launcher). `perf stat -e page-faults,cycles:u,cycles:k` separates kernel time: repeated build-and-free benches (`split_bench` medians) page-fault after glibc trims the heap (confirm with `GLIBC_TUNABLES=glibc.malloc.trim_threshold=4000000000`). For inlining, compile the TU with `-fopt-info-inline-missed=<file>` (e.g. `sapi/c_api.cpp` holds the connection loops); `--param max-inline-insns-single=<n>` sweeps give a function's inlining threshold, and `-fdump-ipa-inline-details` shows GCC's size estimate as callees are inlined.
- Heap profile: `valgrind --tool=massif` on `bench3d` with `GRID_ONLY=1`, then `ms_print` (read the `(peak)` snapshot, not the last one).
- Never `pkill -f` a pattern that also appears in the same command line: it kills its own shell (exit 144); check with `pgrep -fa` instead.
- Run the simplify/review workflow before every commit request, test-only commits included.
- Run benchmarks (15–90 min) in the Bash tool's background mode, which notifies on completion (`nohup` with a `pgrep -f` watcher matches itself); meanwhile build nothing and start no CPU-heavy agents.

## Conventions

- Every source file starts with the GPL-2.0 NEST GPU license header (`<filename>` / "This file is part of NEST GPU").
- On this branch the scope for conventional commits is `sapi`, e.g. `fix(sapi): ...`, `chore(sapi): ...`.
- Comments never cite audit or plan items; they state the reason. External references: each cited at most once across `sapi/`, scholarly DOIs first, verified (resolved, authors, title, venue, year, supported claim) before adding.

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
- Build: ```taskset -c 0-11 cmake --build /work/sapi-update/build -j```
- Install: ```cmake --install /work/sapi-update/build```
- Presets (from `nest-gpu/`): ```cmake --preset dev``` configures `nest-gpu/build/dev` (C++ tests, `with-sapi-werror`, compile database; `default` is a plain build in `build/default`); then `cmake --build --preset dev` and `ctest --preset dev` (or `--preset sapi`). The main build dir above stays the reference for these instructions.
- Run C++ SAPI tests: ```cd /work/sapi-update/build && make sapicheck``` (builds the tests, then `ctest -L sapi`)
- Build the SAPI doxygen documentation: ```cmake --build /work/sapi-update/build --target sapi_doc``` (HTML in `build/doc/doxygen/sapi/html`, warnings in `build/doc/doxygen/sapi/warnings.log`; target `doc` builds all documentation)
- Run all tests: ```ctest --test-dir /work/sapi-update/build --output-on-failure``` (labels `sapi`, `mpi`, `memcap`, `python`, `gpu`, `install`; `-L <label>`, `-R <name>`, `--rerun-failed`)

## Compilation

- Load the venv first, then build and install after every change to the repository; configure only on first use and after CMake-file, branch or new-source changes, each time with a clean build directory.
- Pin every compilation to the P-cores with `taskset -c 0-11`: the CMake build, `build_ab_lib.sh`, `build_tools.sh`, `verify_tree.sh` and hand-compiled drivers or units (the scripts do not pin themselves: run them as `taskset -c 0-11 <script>`). The flags use `-march=native`, which on this hybrid CPU resolves per core (a compiler on a P-core assumes a 48 KB L1 data cache, `--param=l1-cache-size=48`; on an E-core 32 KB), so unpinned builds of the same code can be tuned differently, e.g. the two sides of an A/B. Pin on the command line only, never in a `CMakeLists.txt`.
- A new `sapi/*.cpp` must be added to `sapi_kernel_sources`, a new public `*.h` to `sapi_kernel_headers` (the header file set: installed, and its directory is an include directory of every user) in `sapi/CMakeLists.txt`; then clean rebuild. Third-party headers (`sapi/thirdparty`) are listed nowhere and not installed.
- The build (empty `CMAKE_BUILD_TYPE`) and `build_ab_lib.sh` keep asserts on; nothing defines `NDEBUG`, so `#ifdef NDEBUG` code is never compiled by default. To see its effect, compile the unit by hand with the flags of `build/sapi/CMakeFiles/sapi_kernel.dir/flags.make` plus `-DNDEBUG` (HEAD tree via `git archive`) and compare with the skill's `fn_diff.py`.
- `cmake --install` never deletes files: after renaming or removing a `pythonlib/` file, delete the stale copy in `venv-ngpu/lib/python3.*/site-packages/nestgpu/`.
- Template members that nothing calls (e.g. a new move assignment) are never compiled by the build: check their bodies in a scratch unit with explicit instantiation (`template X<Coord3D> &X<Coord3D>::operator=(X &&) noexcept;`, `spatial_manager.cpp`'s include order).
- Editor (clang language server) diagnostics on SAPI files are spurious here (without a compile database it finds no standard headers or `config.h`): trust the GCC build, not them. For real ones, configure the `dev` preset (`cmake --preset dev` in `nest-gpu/`, writes `build/dev/compile_commands.json`) and run `clangd --compile-commands-dir=nest-gpu/build/dev --query-driver=/usr/bin/c++` (Homebrew clangd finds GCC's standard headers only through `--query-driver`): SAPI sources, headers and tests then show 0 diagnostics (`clangd --check=<file>` also prints `tweak: … FAIL` lines, which are refactoring probes, not diagnostics).

## Tests

- C++ tests (`testsuite/sapi/*.cpp`): CTest cases `sapi.<test>.np<N>` (110: every test at np 1, the `multi_processing_tests` also at np 2-4), run from `build/testsuite/sapi/` where they are built; `make sapicheck` builds them and runs `ctest -L sapi`; exit 0 = all passed. No install needed. Serial by default; under `ctest -j`, every run through `mpiexec` still runs alone (`RUN_SERIAL`): mpiexec binds ranks to cores counting from core 0 for every launch, so concurrent launches would share cores.
- Python tests:
  - `ctest --test-dir build -L python` runs all of them (`python.unit.d<D>.<shape>.np<N>`, `python.gpu.d<D>.np<N>`, `python.converters`, `python.spatial`) against the package staged in `build/pythonlib/nestgpu` by the build (no install needed, but build after editing `pythonlib/`: ctest does not restage).
  - `-L python` also includes the installed-package cases (`install.import`, `install.unit_np1`, plus the `install.prepare`/`install.cleanup` fixtures they pull in; 22 in all), so `-L python -LE install` runs only the 18 staged ones. `-L install` runs the installed-package checks in a private prefix (fixtures `install.prepare`/`install.cleanup`, which need a complete build, plus `install.runpath`, `install.import`, `install.unit_np1`). The `python` cases need the GPU (label `gpu`); `install.prepare`, `install.cleanup` and `install.runpath` do not.
  - By hand (from `nest-gpu/`, against the installed package), each with N = 1 and 2: `mpirun -np N python testsuite/python/sapi_unit_test.py --dims {2,3} --shape {rectangle,triangle,hexagon}` (12 runs; every spatial call, user input read back, ownership/splits/modes/RNG vary per shape) and `mpirun -np N python testsuite/python/sapi_gpu_test.py --dims {2,3}` (4 runs; GPU connections equal SAPI's). Each grid is its own run, because the CAPI holds one manager and grid per process (`CAPI::reset` is not exposed). Load the venv and build and install since the last change; exit 0 = success.
  - `python testsuite/python/test_ctypes_converters.py` (serial, no pytest: runs every `test_*` function, exit 0 = all passed) after changes to `pythonlib/ll_sapi.py` or the structs it mirrors; likewise `python testsuite/python/test_spatial.py` after changes to `pythonlib/spatial_functors.py` (the `nestgpu.spatial` expressions for `"p"`, `"weight"` and `"delay"`) or their key expansion in `compute_spatial_connections`. A new `test_*` function in either is picked up automatically.
- New tests: add the source to `sapi_tests_sources` in `testsuite/sapi/CMakeLists.txt` (unlisted sources are never built), MPI tests also to `multi_processing_tests`, tests with deliberately oversized inputs also to `memory_capped_tests`; shared headers go in `sapi_tests_helper_headers`. Changing that CMake file means a clean rebuild. Test code follows the main page's "Tests" paragraph. NDEBUG check: compile every test with the test flags plus `-DNDEBUG -Wall -c` in the scratchpad; 0 `-Wunused-function` expected.
- `build/install_manifest.txt` describes only the last install: `ctest` (fixture `install.prepare`) overwrites it with its private `test-install` prefix. Compare manifests by path relative to the prefix, or reinstall first.
- Sphinx docs (`doc/htmldoc`): build in a scratch venv with `doc/requirements.txt` (Python 3.10–3.12; e.g. `uv python install 3.10`), `sphinx-build -b html . <out>` in `doc/htmldoc`. HEAD already has 297 warnings (generated model pages): compare the sorted, path-normalized warning list with a HEAD build, not the count alone. The HEAD tree must be a full `git archive HEAD` (model pages are generated from `src/`; a `doc/`-only archive gives 0 warnings), and both builds need fresh output directories (a reused one skips unchanged pages). Rebuild right before each commit: files can change after the last check. The SAPI reference is copied in from `build-doc/sapi/html` when present (`cmake -S doc/doxygen -B build-doc`).
- User-guide snippets (`doc/htmldoc/guides/spatially_structured_networks.rst`): run each with `mpirun -np 1` and `2`, and the snippets of a section in sequence in one script (later snippets can shadow earlier names). `GetConnections` needs `Calibrate()` first; NEST GPU parameter names differ from NEST's (e.g. `iaf_psc_exp` has `V_m_rel`).
- Scratch `mpirun` probes: wrap each run in `timeout`; an exception on one rank leaves the others waiting forever.
- `/usr/bin/time` and `bc` are not installed: time runs with the bash `time` keyword.
- Thread-count reproducibility checks need at least 100 neurons per thread in a tile or leaf (the batching threshold); smaller populations hide the thread dependence of non-balanced modes.
- Fixed degrees are drawn per rank pair (note 20): with several ranks a driver gets K connections from each partner rank, so tests check K per (driver, partner rank). Target tiles need the squeezed or balanced mode (free mode throws).
- Only tests listed in `multi_processing_tests` are valid under `mpirun -np >1`; the others are serial and may assert a single-rank layout.
- `mpirun` logs can contain binary bytes: search them with `grep -a`, or an empty result hides the match.
- FMA contraction (`-ffp-contract=fast`; `off` measured 3–8% slower, not used): one expression can round differently at different inlined call sites, or after a refactor of nearby code. Tests comparing recomputed values use tolerances scaled to the geometry, not exact or absolute `almost_equal`. If a refactor changes the fingerprint in the last bits, dump intermediate data bit for bit in a scratch program to localize it before re-baselining.
- Geometry tests: `geometry_test_helpers.h` holds the reference polygons and samplers, and `exact_geometry_test.cpp` checks the mask/tile filters against an independent oracle (`geometry_oracle.h` for the generic part, `geometry2d_oracle.h` for 2D; `exact_geometry3d_test.cpp` with `geometry3d_oracle.h` for 3D, every 3D filter tight). Any change to `tile_overlap`, `tiles_within_mask_range` or `overlap_with_tile_surface` must keep both passing; the 2D gap checks (`EXACT_NONCIRCULAR_B1/B2`) are on.
- Filter margin and cell tolerances: `blueprint_headroom_test` (margin ≥ 10 × the node test's overshoot, measured 12.6), `thin_tiles3d_test`, `node_test_scale_test` and `cell_tolerance_test` guard them; when one fails, the probes in `documentation/audit_2026-12-15/probes/` (compile lines in their headers) print the full tables. Background: `documentation/sapi_tolerances_and_margins.md`.
- Test-only checks that must also hold under NDEBUG use a `require()` helper, not `assert`.
- Threshold and sampling tests must not pass vacuously: a case with nothing to measure fails (`require`, not an early `return`), and checks reached through `continue` are counted and required non-zero.
- Test diagnostics go to stderr: `require` aborts before buffered stdout is flushed.
- `compute_spatial_connections` also creates the connections on the GPU. `sapi_gpu_test.py` gives each call its own synapse group (`GetConnections(..., syn_group)` separates them) and compares remote-source connections without their source and then grouped per source (on the GPU the source is a local image node; NEST GPU's image map has no C/Python accessor); GPU delays are `(int)round(float delay / resolution)` steps, at least one (smaller delays raise). Calls compared with each other use `p = 1` (with `p < 1` the random draws differ).
- Mutation-check new Python tests: copy the installed `nestgpu` package to the scratchpad, break one rule in the copy, run the test with `PYTHONPATH=<copy>`; each mutation must fail a test.
- CAPI views: `CoordinatesViewStruct` carries positions both ways (insertion input, leftovers, node export): `coordinates_` per dimension (every x, then every y, …), `count_` in points, `indexes_` only for nodes, `dimensions_` set also when empty. C++ test and tool data written point by point must be transposed. Python's `from_positions` takes both layouts (`point_major`; square inputs need it).
- Including `grid_generation.h` in a test needs `bounding_box.h` included first. Other template headers are not self-contained either (`tile_grid.h`, `node_slicing.h`, `connection_rules.h`, `mask_tile_processing.h`, `spatial_communication.h`): a new unit copies `spatial_manager.cpp`'s include order.
- Run new or memory-heavy tests one at a time under `ulimit -v` (e.g. 4 GB per process) before the full `make sapicheck`; unbounded runs have exhausted the machine's memory.
- `capi_error_handling_test` hardcodes each registry's names list in its expected messages; registering a new mask, grid functor, etc. means updating that string.
- `exact_geometry_test`'s `conservative_*` references copy single filter stages; moving a test between stages (e.g. into the per-shape surface test) needs those references updated, even when results are bit-identical.
- Agent-written tests are never compiled by the agent: expect a fix-up round, and check coverage thresholds and test premises (e.g. "push past contact ⇒ overlap" is false for flat sets) against an independent oracle before trusting a failure.
- A new regression test must fail on the old code: compile it in the scratchpad against a `git archive HEAD sapi` tree's `libsapi_kernel.a` (library flags) and run it there, with `-DNDEBUG` to get past asserts.
- Hand-built test against a scratch tree: `c++ -std=c++20 -O3 -march=native -fopenmp -DNDEBUG -I build/libnestutil -I <tree>/sapi -isystem <tree>/sapi/thirdparty -isystem /usr/lib/x86_64-linux-gnu/openmpi/include <test>.cpp <tree>/libsapi_kernel.a -L/usr/lib/x86_64-linux-gnu/openmpi/lib -lmpi` (pinned with `taskset -c 0-11`).
- Compile-time tests (only `static_assert`, e.g. `special_members_test`): the old-code check is `mpicxx -std=c++20 -fopenmp -I build/libnestutil -I <old>/sapi -I <old>/sapi/thirdparty -fsyntax-only <test>` against a `git archive <commit> sapi` tree.
- Python tests on old code: copy the installed `nestgpu` package dir to the scratchpad, overwrite `ll_sapi.py`/`spatial_api.py`/`nestgpu_api.py` with `git show <commit>:pythonlib/<file>`, run with `PYTHONPATH=<copy>` (`mpirun -x PYTHONPATH`); the package loads `libnestgpu.so` from its own dir, so after `nestgpu_C`/`sapi` changes install before any Python run.
- Background Python runs: `source` the venv inside the backgrounded command itself (it starts without it); don't edit `pythonlib/` or `testsuite/python/` while a background run uses the installed package, or it runs the new test against the old package.
- Test geometry: `Tile(shape, center, {side}, {angle})` takes real degrees (`space_t`, exact rotations at exact multiples of 90), turned clockwise, and needs side² > `SP_EPSILON`. Parallelogram/parallelepiped mask params are half-edges e0, e1(, e2) (corners anchor ± e0 ± e1 (± e2); edges 2e0, 2e1 from the corner anchor − (e0 + e1)); triangular params are the edge vectors from the anchor vertex.

## Formatting

- Format after every edit, before building: `pre-commit run --all-files` in the repository (venv loaded; runs `clang-format`, `ruff format` and the extra hooks; configs in the nest-gpu root). It only checks files git knows: `git add -N <new files>` first. No linting required.
- `pre-commit` exits 1 on the run that reformats; rerun once before reading it as a failure. clang-format does not reflow comments and ruff does not reflow docstrings: keep both within 80 columns and reflow by hand (`awk 'length > 80'` counts bytes, so a `±` line can be a false hit).
- The commit hook scans the staged changes (gitleaks), which can flag lines that `--all-files` passed (e.g. `"sapi", dirs_exist_ok=True` as an API key): run `pre-commit run` after `git add`, and rewrite a false positive rather than adding an ignore marker.
- Markdown docs (`sapi_mainpage.md`): reflow by hand without splitting a code span across lines; `awk '{n=gsub(/`/,"`"); if (n%2) print NR": "$0}' <file>` must print nothing (doxygen does not warn).

## Architecture

Build targets and how they layer:

```text
pythonlib/ (ctypes)  ──►  libnestgpu.so  (nestgpu/nestgpu_C.cpp: flat C API)
                              ├── nestgpu_kernel  (src/: CUDA simulator core)
                              └── sapi_kernel     (sapi/: C++ spatial API, static)
```

- **`src/`**: the GPU simulator. Neuron models (`aeif_*`, `iaf_*`, `izhikevich*`, each `.cu` + `.h` + often `_kernel.h`/`_rk5.h` for the RK5 adaptive solver), connection storage (`conn12b`/`conn16b`, `connect*.cu`, `remote_connect*`), spike buffers, and the `NESTGPU` class in `nestgpu.h/.cu`.
- **`nestgpu/nestgpu_C.cpp`**: the C ABI that wraps both `NESTGPU` and SAPI. It holds a single static `sapi::CAPI capi` and translates SAPI results into simulator node/connection creation. Errors cross the boundary through `propagate_error.h` macros, not exceptions.
- **`pythonlib/`**: installed as the `nestgpu` Python package. `nestgpu_api.py` loads `libnestgpu.so` with `ctypes.CDLL` and exposes the NEST-like API; `spatial_api.py` holds the spatial wrappers (imports `_nestgpu` and the node/synapse helpers from `nestgpu_api`; `__init__.py` star-exports both, `spatial_api.__all__` lists the public names). `ll_sapi.py` holds the ctypes struct and type mirrors of SAPI types. `spatial_functors.py` (pure Python, exported as `nestgpu.spatial`) builds the probability, weight and delay functors from expressions and expands them into the raw `prob_*`/`weight_*`/`delay_*` keys. `spatial_api.compute_spatial_connections` translates NEST's `allow_autapses`/`allow_multapses` to `allow_self_connections`/`allow_multiplicity` before `ll_sapi` sees `conn_params`. **The ctypes aliases there (`vp_t`, `nix_t`, `space_t`, …) must stay in sync with the typedefs in `sapi/sapi_config.h`, and ctypes `Structure`s with the C++ structs in `sapi/api_containers.h`.**
- **C/Python boundary**: `nestgpu_C.*` only forwards to `sapi::CAPI`; SAPI data and logic (e.g. the ABI layout table) live in `CAPI`. `CAPI::get_abi_layout` lists every mirrored struct through `SAPI_ABI_FIELD` entries in `api_converters.cpp`, and `ll_sapi.check_abi_layout` compares them with the ctypes mirrors at the first spatial call (`_spatial_call` in `spatial_api.py`): a struct change in `api_containers.h` updates its entries, its mirror and `test_ctypes_converters.py`. `get_*` return copies; `view_*` return read-only zero-copy views, valid until `free_view_gc()` (connection views: until `clear_spatial_connections` or a reset).

### SAPI (`sapi/`)

The library's architecture, pipeline, cross-library rules and coding conventions are documented once, in the doxygen main page `nest-gpu/doc/doxygen/sapi/sapi_mainpage.md` (read it before changing SAPI code; update it when a rule changes, not this file). Everything is in `namespace sapi`, mostly header-only templates over `CoordT` (2D and 3D).

## SAPI working rules

Process rules for changing SAPI (the code rules themselves are in the main page):

- Scope of each kind of work (besides the records in `documentation/`):
  - SAPI: only `sapi/`, `testsuite/sapi/` and the SAPI main page `doc/doxygen/sapi/sapi_mainpage.md`.
  - Python interface (`plan-python-interface.md`, `plan-python-functors.md`): also `pythonlib/ll_sapi.py`, `pythonlib/spatial_functors.py` (exported as `nestgpu.spatial` by `pythonlib/__init__.py`; new package files go in `pythonlib/CMakeLists.txt`), `pythonlib/spatial_api.py`, the `nestgpu_C.*` forwarders and `testsuite/python/`.
  - Build (`plan-cmake.md`, `plan-doxygen-cmake.md`): the CMake files (every `CMakeLists.txt`, `cmake/*.cmake`, `CMakePresets.json`), their templates (including `doc/doxygen/*/Doxyfile.in`), `.github/workflows/` and `doc/htmldoc/installation/`; user options are documented in `cmake_options.rst`, which changes with them.
  - User guide (`plan-spatial-guide.md`): `doc/htmldoc/guides/`.
  - Existing test files change only when asked (include-only fixes after include-tree changes are fine).
- Before adding a function similar to an existing one, ask (the main page's preference: generalize or merge).
- Tests keep one per-grid next node index (`claim_node_sequences` rejects reuse across a grid's populations).
- Translation units: GCC decides inlining per unit, so moving code between units can outline helpers: compare the per-pair functions (size and call targets) with HEAD's object before timing (see Hot path analysis). Per-module units were tried and dropped.
- Inlining limits: after per-pair changes or a compiler change, check the per-pair functions for calls (see Hot path analysis) and record the new minimum before raising the limits. A fifth case in the per-pair `coord_in_mask` dispatchers costs a jump table (measured, `documentation/sapi_performance_notes.md`); an assert before the annulus's outer test cost 1%.
- Correctness fixes on hot paths are benchmarked with a same-session A/B before deciding to keep them.
- User-visible SAPI behavior (Python keys, defaults, errors, reproducibility) is documented in `doc/htmldoc/guides/spatially_structured_networks.rst`: update it with such changes. Claims about NEST in it are backed by verbatim quotes from NEST's documentation (fetched, not from memory).
- Dimension layering: `layer_check.sh` (see Verification; it skips `mask_query_geometry.h`) must report 0 leaks.

## Verification and planning

- Numbered notes ("note 20", "doxygen note 28") are the doxygen notes in `sapi_improvement_plan.md` §7.
- Restart point: the newest dated `##` section of `/work/sapi-update/documentation/progress.md` (status, next step, current fingerprint baseline). Plans: `sapi_improvement_plan.md` (overall), `plan-<topic>.md` per goal; none active (latest completed: `plan-audit-response.md`, the audit response, report `sapi_audit_response.md`; before it `plan-spatial-guide.md`; see progress.md).
- Tools in `/work/sapi-update/documentation/tools` (each described in its README): `cmake_snapshot.sh <build_dir> <out_dir>` (`diff -r` two snapshots before/after a CMake change; CUDA objects are never byte-identical, so compare `cuda_objects.sha256`), `comments_only_check.sh` (comment-only steps; doxygen itself is the `sapi_doc` CMake target, see Conventions), `conversion_ratchet.sh check ../baseline/q0_conversion_warnings.txt`, `link_check.sh`, `run_fingerprint.sh` + `compare_fingerprint.sh`, `layer_check.sh`, `verify_tree.sh`, `sapi_geometry_check`/`sapi_geometry_e2e`, `bench3d --check` and `GRID_ONLY=1`; the A/B suite and its drivers are under Hot path analysis.
- The tools (`sapi_fingerprint`, `sapi_geometry_check`, `sapi_geometry_e2e`, `bench3d`) link `libsapi_kernel.a` statically: run `build_tools.sh` after every library build (after install), or they silently check the old code (the fingerprint reports "identical").
- `run_fingerprint.sh <dir> <label>`, then `compare_fingerprint.sh <dirA> <labelA> <dirB> <labelB>` (e.g. `../baseline q810_fingerprint <dir> <label>`, the current baseline); `layer_check.sh check ../baseline/q7_16_layer_leaks.txt` (run from `documentation/tools`). Baseline labels end in `_fingerprint` (e.g. `q810_fingerprint`), which `compare_fingerprint.sh` expects. Files with more than one rank hold per-rank sections, so new scenarios land mid-file: compare with the new scenario's lines filtered out (`grep -v <name>`).
- The fingerprint drivers keep `q810` comparable across view changes: they transpose their point lists to per dimension before inserting, report leftovers in values (`count_ * dimensions`), hash empty node views with dimension 0, and hash grid vertices in storage order. A view layout change updates all four drivers (`sapi_fingerprint`, `shape_bench`, `grid_bench`, `stress_bench`) the same way.
- Before changing a tool's 2D code paths (`sapi_geometry_e2e`, `sapi_fingerprint`), record its current output with the current binary as the reference: stored baselines can predate later scenarios.
- `sapi_geometry_e2e <threads> [--quick]` needs the thread count (exit 2 = usage).
- Splitting work into several commits: build each intermediate tree alone in the scratchpad (`git archive HEAD` plus the files of that commit, fresh `cmake -Dwith-cpp-tests=ON` build, then `ctest --test-dir build -L sapi`; trees before the CTest change: copy `build/testsuite/sapi/*_test` to `build/tests/sapi/` and run its `run_tests.sh`), fingerprint it with `sapi_fingerprint` linked to that build (`run_fingerprint.sh` runs the binary in its own directory, so copy the scripts next to it), and stage a partial file with `git update-index --cacheinfo` from the verified copy. `documentation/tools/verify_tree.sh <out_dir> <name> <files>…` does all but the staging (background run, one at a time).
- Changes that touch only 3D code: first diff the 2D functions with `fn_diff.py` (`c_api.o` and every object holding 2D code); byte-identical 2D code needs only the new 3D tests and benchmarks. Also run sapicheck, the fingerprint and (per-pair functions) an A/B when 2D code changed: inlining or cloning moved (unit-wide limits), shared generic code or structs changed, enumerators were renumbered (append new names), a 2D switch gained cases, or registries and name lists grew (`capi_error_handling_test`, Python name lists).
- Scratch rebuilds: use fresh directories or `rm -rf "${D:?}"` (the safety check blocks `rm -rf $VAR`).
- Run the simplify/review workflow before every commit request, test-only commits included.

## Hot path analysis

Use the global `hot-path-analysis` skill (scripts in `~/.claude/skills/hot-path-analysis/scripts/`) for timing, inlining, profiling and memory work, with the SAPI context below. These rules hold even without opening the skill:

- Hot-path changes (mask dispatch, per-pair code) need a same-session, interleaved A/B, never a comparison with an old baseline file.
- Before timing, diff the per-pair functions with the skill's `fn_diff.py`: identical code (or PADDING only) that times differently is placement, not the change; differences of 5% or less need the pad builds and are not "noise" until the A-vs-A band rules them out.
- Export and conversion loops outside the per-pair code (e.g. `get_grid_vertices`, position insertion): time them with a scratch CAPI driver per tree, linked to its `build_ab_lib.sh` library.
- Ask the user before the default A/B. Run benchmarks (15–90 min) in the Bash tool's background mode, which notifies on completion (`nohup` with a `pgrep -f` watcher matches itself); meanwhile build nothing and start no CPU-heavy agents.

SAPI context for the skill:

- **Build:** flags in `build/sapi/CMakeFiles/sapi_kernel.dir/flags.make` (GCC, `-std=c++20 -O3 -march=native`, `-falign-functions=64`, inlining limits 160/800; its warning flags do not change code); no `-g`, so `inlined_into.py` needs a scratch build with `-g`. Scratch trees: `git archive <commit> sapi`, then `build_ab_lib.sh <dir>` (library flags, alignment and `INLINE_PARAM` included).
- **Objects:** the per-pair loops and the spatial infrastructure are in `spatial_manager.o`; `c_api.o` holds the ABI layer. Use only the skill's scripts for object, inlining and loop checks. `fn_diff.py` (normalized by default; `--raw` keeps immediates, NOPs and in-function offsets, so a shifted `assert` `__LINE__` shows as DIFF) prints one summary line `functions … ; normalized differing N; only A N; only B N; padding only N`: check that line, not a grep for DIFF. It matches functions by exact name: after a signature change use `--rename`. A no-op refactor is proven by saving `build/sapi/*.o` before the change, then `cmp` and `fn_diff.py` on every object.
- **Focus points:** the per-pair functions (`generate_connections`, `generate_probabilistic_connections`, `generate_fixed_number_connections`, the `coord_in_mask` dispatchers); `find_minimal_displacement` and `anchor_displacement_in_disk` must stay inlined. Expected out-of-line callees: only the recursive tile-level tests (`Mask::tile_overlap`, `recursive_sub_tile_test`, `recursive_bounds_test`); any other call from a per-pair function (e.g. `almost_equal`) means the inlining limits need rechecking. Per-pair call check: `call_targets.py spatial_manager.cpp.o --filter <per-pair regex> --allow 'tile_overlap|recursive_sub_tile_test|recursive_bounds_test'`. For inlining reasons compile `sapi/spatial_manager.cpp` (the connection loops) with `-fopt-info-inline-missed`.
- **Drivers:** `sapi_fingerprint`, `shape_bench`, `grid_bench`, `stress_bench`, `bench3d` (with `-I testsuite/sapi`) and `split_bench`, each compiled with the library flags against its own tree's `sapi/` headers (the templates are instantiated in the driver), plus `_p0`/`_p128` pad builds of `bench3d`, `shape_bench` and `stress_bench`; one bin dir per tree.
- **Default A/B:** `ab_run.sh <A_bin> <B_bin> <out>`: every driver, 4 alternating rounds (A B B A), `perf stat` once per side, 2 pad rounds, about 30 min. One disturbed run moves the median of 2 samples: rerun the affected driver alone (8 alternating runs) before concluding.
- **Machine:** i7-12800H, P-cores 0–11 (SMT pairs 0/1, 2/3, …), E-cores 12–19. A/B pinning: whole P-cores, one thread each (`OMP_NUM_THREADS=4 OMP_PLACES="{0},{2},{4},{6}" OMP_PROC_BIND=close`, `mpirun --bind-to none -np 1 [-x VAR] taskset -c 0,2,4,6 <bin>`; `-x` goes before `taskset`); E-cores and SMT siblings stay idle. Counters single-threaded on CPU 4 with `cpu_core/` events.
- **Profiling:** `sapi_fingerprint` run directly (MPI singleton). Repeated build-and-free benches (`split_bench` medians) page-fault after glibc trims the heap. Heap profile: massif on `bench3d` with `GRID_ONLY=1`.
- **Peak memory A/B:** `NODES=600000 SPLITS=3 mpirun --bind-to none -np 2 -x NODES -x SPLITS bench3d 2 <prefix>`; `vmhwm_kb` is the process maximum, so only the first grid's (box) value compares.
- **Call sites, template instantiations included:** mark the function `[[deprecated("X")]]` in a scratch copy of `sapi/` and compile `sapi/*.cpp` and `testsuite/sapi/*.cpp` with `-fsyntax-only`.

## Conventions

- Every source file starts with the GPL-2.0 NEST GPU license header (`<filename>` / "This file is part of NEST GPU").
- On this branch the scope for conventional commits is `sapi`, e.g. `fix(sapi): ...`, `chore(sapi): ...`.
- Comments never cite audit or plan items; they state the reason. External references: each cited at most once across `sapi/` and `pythonlib/`, scholarly DOIs first, verified (resolved, authors, title, venue, year, supported claim) before adding; the claim must be found in text that was actually read: a paywalled source whose text cannot be read does not qualify, and an openly readable web source (e.g. MathWorld, Bourke) is the fallback.
- Doxygen (`plan-doxygen.md`): `/** */` blocks with `@` commands per `documentation/doxygen_style.md`. A `@defgroup` gets its own block, placed before the file's `@file` block. A comment-only step is proven with `documentation/tools/comments_only_check.sh` (objects differ anyway: moved lines shift `assert` `__LINE__`), and its files must have 0 warnings from `cmake --build /work/sapi-update/build --target sapi_doc` (warnings go to `build/doc/doxygen/sapi/warnings.log`, not the console). Give each accuracy reviewer at most about five files.
- A documented `operator=` needs `@return` (and `@param` when its parameter is named): a one-line `/** … */` warns, while deleted members inside `@cond` need nothing.
- New claims in `sapi_mainpage.md` are fact-checked against the code with reviewers (at most about five sections each) before committing.
- Wording in comments and docstrings: "the local rank" for a single rank's perspective (not "this rank"/"the rank"); descriptive length names (`edge_length`, `height_length`, `x_length`, `region_side_length`), never one-letter lengths like `a`, `b`, `h`.
- When correcting a claim in a comment or doc, grep `sapi/`, the main page, the guide and `documentation/sapi_tolerances_and_margins.md` for other statements of it (headers often repeat what a `.cpp` says).

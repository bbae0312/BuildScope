# BuildScope

BuildScope selects CTest tests for changed files in a CMake project. It prints a dependency path for every selection. If a change has no path to a test, it selects the whole suite.

## Run the example

Use a C++17 compiler, Python 3.9+ and CMake with CTest. Running a subset with `--run` requires CTest 3.29+. The Python code uses only the standard library.

```sh
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
python3 tools/select_tests.py -S examples/shop -B build/shop src/pricing.cpp --run
```

The shop has three tests. Changing the subtotal calculation affects the price test and checkout. The postage test exercises shipping fees independently.

```text
mode=selected
test:checkout   file:src/pricing.cpp -> target:pricing -> target:checkout_check -> test:checkout
test:prices     file:src/pricing.cpp -> target:pricing -> target:price_check -> test:prices
selected=2/3
```

Try these from the BuildScope root. Changed paths are relative to the project given by `-S`.

```sh
python3 tools/select_tests.py -S examples/shop -B build/shop tests/checkout.cpp
python3 tools/select_tests.py -S examples/shop -B build/shop src/pricing.hpp src/shipping.cpp
python3 tools/select_tests.py -S examples/shop -B build/shop removed.hpp
```

The first selects one test. The second reaches all three through known dependencies. The third falls back to the full suite because the header is unknown.

## CTest prerequisites

BuildScope keeps tests linked by a CTest `DEPENDS` property together.
For example, add this line to the shop's `CMakeLists.txt` before running the example.

```cmake
set_tests_properties(checkout PROPERTIES DEPENDS prices)
```

A change to `tests/checkout.cpp` now selects both `prices` and `checkout`.
A change to `tests/price.cpp` also selects both. Postage stays out.
The selector adds two directed edges per relationship so the existing
breadth-first search visits the entire connected group, including indirect
prerequisites. The printed path explains inclusion. CTest handles execution
order. A shared prerequisite can grow the selected group.

## Plan parallel CI jobs

After building BuildScope, run the following from the repository root.

```sh
echo '{"checkout": 8, "prices": 5, "postage": 7}' > build/durations.json
python3 tools/select_tests.py -S examples/shop -B build/shop src/pricing.cpp src/shipping.cpp --shard-plan build/jobs.json --shards 2 --durations build/durations.json
cat build/jobs.json
python3 tests/test_shards.py
```

The planner treats each connected prerequisite group as one job. It places
the longest estimated job on the least loaded worker first. Ties use sorted
test names and then worker index. This greedy heuristic gives reproducible
assignments without guaranteeing the shortest schedule. Optional durations
are positive integer milliseconds. Unmeasured tests cost 1 ms by default.

Pick a zero-based worker from `shards` (2 by default, 1 to 256 supported).
Skip empty lists. In an isolated build per worker, write its `tests` one per
line to a file and pass that file to CTest 3.29+ with `--tests-from-file`.
CTest orders prerequisites. Fixture, serial, resource and unresolved dependency
constraints put everything on the first worker and set `fallback`.
The estimates exclude setup and parallelism within a worker. The plan only
describes assignment. Adding `--run` still runs the selection locally once.

## Use a Git change

```sh
python3 tools/select_tests.py -S ../project -B build/project --base HEAD --run
```

`--base REV` compares that commit with the working tree under the source directory, including staged changes, unstaged changes and non-ignored untracked files. Renames include both paths. A clean comparison prints `mode=none` and skips the build. Keep the build directory outside the source tree or ignore it in Git.

For a nonempty change the script configures and builds the project, even when you omit `--run`. Only use it on trusted projects. Add `--run` to execute tests and propagate CTest's exit status. If you built BuildScope elsewhere, pass `--binary path/to/buildscope`.

## How it works

1. Python requests the CMake File API's `codemodel-v2` and reads the targets, listed sources and dependency IDs. It reverses prerequisite edges so a change to a library leads to its consumers.
2. It matches the first command path in `ctest --show-only=json-v1` to the exact executable artifact. Test names, target names and binary filenames can differ.
3. The C++ selector walks the graph breadth-first, keeps one path per test and writes a sorted list of test names. CTest reads that list with `--tests-from-file`.

The integration test in `tests/test_cmake.py` adds a one-cent bug to a temporary copy of the shop. With CTest 3.29+, it checks that the selected run and the full run fail on the same two tests. The full suite still runs in BuildScope's CI.

## Measure selection on the shop example

Build the selector first. With Git and CMake/CTest 3.29+ installed, run

```sh
python3 tools/benchmark.py --repeat 3 --out build/benchmark.json
```

The benchmark copies the shop libraries into a temporary Git repository. It checks 200 passing cases before changing the price for orders of three, moving the free-shipping boundary by one cent, combining both edits and finally changing only a CMake comment. Each scenario starts from the same sources. The 200 cases use three executables with different inputs.

Each trial runs the selected tests and the full suite serially on the same build, alternating their order. The JSON report contains raw times and medians in milliseconds. Selection includes Git, CMake metadata reads, CTest discovery and the C++ selector. Both paths exclude configuration and compilation. Compare `selection_plus_ctest` with `full_ctest` to see whether the saved tests cover the cost of choosing them.

A seeded failure is expected. The benchmark compares failing test names, reports missing or extra failures and exits nonzero on disagreement. An unexpected test inventory or inconsistent repetitions invalidate the run. This synthetic example exercises selection behavior. Use representative project changes to estimate CI savings.

## Limits

- Use a single-configuration generator such as Unix Makefiles or Ninja. Configuration errors, build errors, duplicate test names and an empty test inventory stop the command.
- A test with an unmapped executable, a script wrapper, an unresolved test dependency or required fixtures triggers full selection. CTest still applies its own test settings.
- The graph covers sources and headers listed on targets. It cannot see every compiler include, runtime file or dynamically loaded library. An unlisted header normally triggers full selection. A partially declared dependency can still lead to missed tests. Compare with full runs before using selection as a CI gate.

## Run the C++ selector by itself

```sh
c++ -std=c++17 src/main.cpp -o buildscope
python3 tests/test_cli.py ./buildscope
./buildscope examples/dependencies.txt include/common.hpp
```

Each line in the graph gives a dependency followed by its dependent. Double-quote a node containing spaces. Pass `--tests-file PATH` before the graph to write the selected test names, one per line. In this mode, full selection covers only tests in the supplied graph.

## v2: Compiler dependencies and graph optimization

- Compiler-generated header dependencies from CMake Unix Makefiles.
- Integer node IDs and vector-based adjacency lists.
- Multi-source BFS with shortest dependency explanations.
- Reverse reachability checks for conservative full-suite fallback.

### Graph benchmark

Synthetic graphs with highly overlapping dependencies,
compiled with C++17 and `-O3` on macOS ARM64.

| Modules | Changed files | v1 | v2 | Speedup |
|---:|---:|---:|---:|---:|
| 10,000 | 100 | 179.83 ms | 9.40 ms | 19.13x |
| 50,000 | 100 | 956.33 ms | 27.04 ms | 35.36x |
| 100,000 | 100 | 1956.02 ms | 44.30 ms | 44.15x |

All nine benchmark scenarios produced identical test selections.
Results are medians of five timed runs, including graph loading
and output generation.

### CTest benchmark

The 200-test synthetic fixture missed none of the seeded failures
across four change scenarios. Selective runs reduced the test
count by 25% for pricing and shipping changes.

Selection overhead can make full-suite scenarios slower.

### Limitations

Compiler dependency collection currently supports Unix Makefiles
with GCC-style dependency metadata. Missing or unsupported
metadata triggers conservative full-suite selection.

The benchmarks use synthetic workloads and do not establish
production CI speedups or general regression-detection guarantees.
Runtime dependencies and stale metadata remain limitations.

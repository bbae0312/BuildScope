# BuildScope

An experiment in selecting tests affected by a code change. BuildScope follows a dependency graph from changed files through build targets to tests and explains why each test was selected.

## Try it

Requires a C++17 compiler and Python 3. With CMake installed:

```sh
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
./build/buildscope examples/dependencies.txt include/common.hpp
```

Alternatively:

```sh
c++ -std=c++17 src/main.cpp -o buildscope
python3 tests/test_cli.py ./buildscope
./buildscope examples/dependencies.txt include/common.hpp
```

Example output:

```
mode=selected
test:app    file:include/common.hpp -> target:core -> target:app -> test:app
test:core   file:include/common.hpp -> target:core -> test:core
```

Each row of the example graph contains a dependency and its dependent. A breadth-first search follows these edges, records a path and avoids revisiting nodes. Paths with no mapped tests trigger a full selection of the tests listed in the supplied graph. An invalid graph returns an error.

## Status

This version uses a small hand-written graph. It does not yet discover CMake dependencies or launch tests from a user's project. Full selection only includes tests declared in the supplied graph.

## Next steps

- [ ] Discover build targets and dependencies from CMake metadata.
- [ ] Map CTest tests to their targets and select paths from a Git diff.
- [ ] Check selection against full test runs on real changes, including unknown files and deleted headers.
- [ ] Record runtime, selected test counts and any missed failures.

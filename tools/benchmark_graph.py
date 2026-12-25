import json
import subprocess
from pathlib import Path
from statistics import median
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"

ENGINES = {
    "v1": BUILD / "engine-v1",
    "v2": BUILD / "engine-v2",
}

def make_graph(size):
    path = BUILD / f"graph-{size}.txt"

    with path.open("w") as f:
        for i in range(100):
            f.write(f"file:src/file{i}.cpp target:hub\n")

        for i in range(size):
            f.write(f"target:hub target:module{i}\n")

            if i % 100 == 0:
                f.write(f"target:module{i} test:test{i}\n")

    return path

def run(binary, graph, changes):
    start = perf_counter()

    result = subprocess.run(
        [str(binary), str(graph), *changes],
        capture_output=True,
        text=True,
        check=True,
    )

    elapsed = (perf_counter() - start) * 1000
    lines = result.stdout.splitlines()

    assert lines[0] == "mode=selected"

    tests = {
        line.split("\t")[0]
        for line in lines
        if line.startswith("test:")
    }

    return elapsed, tests

results = []

for size in (10000, 50000, 100000):
    graph = make_graph(size)

    for count in (1, 10, 100):
        changes = [
            f"src/file{i}.cpp"
            for i in range(count)
        ]

        timings = {"v1": [], "v2": []}
        expected = {
            f"test:test{i}"
            for i in range(0, size, 100)
        }

        for name, binary in ENGINES.items():
            _, tests = run(binary, graph, changes)
            assert tests == expected

        for repeat in range(5):
            order = ("v1", "v2") if repeat % 2 == 0 else ("v2", "v1")

            for name in order:
                elapsed, tests = run(
                    ENGINES[name], graph, changes
                )

                assert tests == expected
                timings[name].append(elapsed)

        old = median(timings["v1"])
        new = median(timings["v2"])

        row = {
            "modules": size,
            "changed_files": count,
            "selected_tests": len(expected),
            "v1_ms": round(old, 3),
            "v2_ms": round(new, 3),
            "speedup": round(old / new, 2),
            "identical_selection": True,
            "samples_ms": timings,
        }

        results.append(row)

        print(
            f"modules={size:6} "
            f"changes={count:3} "
            f"v1={old:10.2f}ms "
            f"v2={new:10.2f}ms "
            f"speedup={old/new:7.2f}x "
            f"tests={len(expected)}",
            flush=True,
        )

report = BUILD / "graph-benchmark.json"
report.write_text(json.dumps(results, indent=2) + "\n")
print(f"Report: {report}")

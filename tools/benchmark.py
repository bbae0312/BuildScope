"""Compare selected and complete CTest runs on the same temporary shop build."""
import argparse
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import median
from time import perf_counter

import select_tests as scope

# Each edit is applied to a private copy of the unmodified example.
EDITS = {
    "pricing": ("src/pricing.cpp", "unit_cents * quantity;", "unit_cents * quantity + (quantity == 3);"),
    "shipping": ("src/shipping.cpp", ">= 5000", "> 5000"),
    "unmapped": ("CMakeLists.txt", "enable_testing()", "enable_testing()\n# Config change"),
}
SCENARIOS = {"pricing": ["pricing"], "shipping": ["shipping"],
             "both": ["pricing", "shipping"], "unmapped": ["unmapped"]}


def make_project(source):
    shutil.copytree(scope.ROOT / "benchmarks/shop", source)
    shutil.copytree(scope.ROOT / "examples/shop/src", source / "src")
    for args in (["init", "-q"], ["add", "."],
                 ["-c", "user.name=Benchmark", "-c", "user.email=bench@example.invalid",
                  "-c", "commit.gpgsign=false", "commit", "-qm", "shop baseline"]):
        subprocess.run(["git", *args], cwd=source, check=True)


def apply_edits(source, originals, edits):
    for key, (file, old, new) in EDITS.items():
        text = originals[key]
        if text.count(old) != 1:
            raise ValueError(f"fixture changed: expected one {old!r} in {file}")
        if key in edits:
            text = text.replace(old, new)
        path = source / file
        if path.read_text() != text:
            path.write_text(text)


def compare_failures(full, selected):
    return {"full_failures": sorted(full), "selected_failures": sorted(selected),
            "missed_failures": sorted(full - selected), "extra_failures": sorted(selected - full)}


def run_tests(build, expected, listing=None):
    report = build / "result.xml"
    report.unlink(missing_ok=True)
    command = ["ctest", "-j", "1", "--no-tests=error", "--output-junit", report]
    if listing is not None:
        command.extend(["--tests-from-file", listing])
    start = perf_counter()
    result = subprocess.run(command, cwd=build, capture_output=True, text=True)
    elapsed = (perf_counter() - start) * 1000
    if not report.exists():
        raise ValueError("CTest produced no report: " + result.stderr)
    cases = ET.parse(report).findall("testcase")
    actual = {case.attrib["name"] for case in cases}
    if actual != expected or len(cases) != len(expected):
        raise ValueError("CTest ran a different set of tests than requested")
    if any(case.find("skipped") is not None or case.find("error") is not None for case in cases):
        raise ValueError("invalid sample: skipped test or test execution error")
    failed = {case.attrib["name"] for case in cases if case.find("failure") is not None}
    if result.returncode != (8 if failed else 0):
        raise ValueError(f"unexpected CTest exit {result.returncode}: {result.stderr}")
    return elapsed, failed


def measure(binary, source, build, inventory, repeat):
    samples = []
    listing = build / "chosen.txt"
    for index in range(repeat):
        start = perf_counter()
        paths = scope.changed_files(source, "HEAD")
        edges, executables = scope.target_graph(source, build, scope.read_targets(build))
        names = scope.select(binary, paths, edges, executables, scope.read_tests(build), listing, quiet=True)
        selected = set(names)
        selection_ms = (perf_counter() - start) * 1000
        subset = listing if selected != inventory else None
        if index % 2:
            chosen_ms, chosen_failures = run_tests(build, selected, subset)
            full_ms, full_failures = run_tests(build, inventory)
        else:
            full_ms, full_failures = run_tests(build, inventory)
            chosen_ms, chosen_failures = run_tests(build, selected, subset)
        outcome = compare_failures(full_failures, chosen_failures)
        if index and (outcome != previous or selected != previous_names):
            raise ValueError("test selection or results varied across repetitions")
        previous, previous_names = outcome, selected
        samples.append({"selection": selection_ms, "selected_ctest": chosen_ms,
                        "selection_plus_ctest": selection_ms + chosen_ms, "full_ctest": full_ms})
    times = {key: median(s[key] for s in samples) for key in samples[0]}
    return {"changed_files": paths, "total": len(inventory), "selected": len(selected),
            "reduction_pct": 100 * (len(inventory) - len(selected)) / len(inventory),
            "median_ms": times, "samples_ms": samples, **outcome}


def benchmark(binary, repeat, directory):
    source, build = directory / "shop", directory / "build"
    make_project(source)
    originals = {key: (source / edit[0]).read_text() for key, edit in EDITS.items()}
    scope.configure(source, build, quiet=True)
    inventory = {test["name"] for test in scope.read_tests(build)}
    if len(inventory) != 200 or run_tests(build, inventory)[1]:
        raise ValueError("expected 200 passing baseline tests")
    results = {}
    print("Change       Tests    Select + CTest    Full CTest   Missed / failing")
    for name, edits in SCENARIOS.items():
        apply_edits(source, originals, edits)
        scope.configure(source, build, quiet=True)
        item = measure(binary, source, build, inventory, repeat)
        results[name] = item
        times = item["median_ms"]
        print(f"{name:10} {item['selected']:3}/{item['total']}   "
              f"{times['selection_plus_ctest']:10.1f} ms   {times['full_ctest']:9.1f} ms"
              f"       {len(item['missed_failures'])} / {len(item['full_failures'])}", flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=scope.ROOT / "build/buildscope")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--out", type=Path, default=Path("build/benchmark.json"))
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    if not args.binary.is_file():
        parser.error("build BuildScope first or pass --binary")
    if b"--tests-from-file" not in subprocess.check_output(["ctest", "--help"]):
        parser.error("benchmark requires CMake and CTest 3.29+")
    with tempfile.TemporaryDirectory() as tmp:
        results = benchmark(args.binary.resolve(), args.repeat, Path(tmp).resolve())
    data = {"fixture": "shop-200", "repeat": args.repeat, "platform": platform.platform(),
            "ctest": subprocess.check_output(["ctest", "--version"], text=True).splitlines()[0],
            "build_included": False, "scenarios": results}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {args.out}")
    return int(any(item["missed_failures"] or item["extra_failures"] for item in results.values()))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError, ET.ParseError) as error:
        sys.exit(f"benchmark: {error}")

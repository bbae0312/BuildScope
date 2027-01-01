"""Build a CMake project and ask BuildScope which CTest tests a change affects."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from compiler_deps import compiler_edges, DependencyError
from shards import plan_shards

ROOT = Path(__file__).resolve().parents[1]


def changed_files(source, base):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=source).decode("utf-8")

    commit = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip()
    # A rename must also report the old path, even when the new path is mapped.
    tracked = git("diff", "--relative", "--no-renames", "--name-only", "-z", commit, "--", ".")
    new = git("ls-files", "--others", "--exclude-standard", "-z", "--", ".")
    return sorted(set(filter(None, (tracked + new).split("\0"))))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def configure(source, build, *, quiet=False):
    api = build / ".cmake/api/v1"
    query = api / "query/codemodel-v2"
    query.parent.mkdir(parents=True, exist_ok=True)
    query.touch()
    output = subprocess.DEVNULL if quiet else sys.stderr
    subprocess.run(["cmake", "-S", source, "-B", build], check=True, stdout=output)
    # CTest can omit the command for executables that have not been built yet.
    subprocess.run(["cmake", "--build", build], check=True, stdout=output)
    return read_targets(build)


def read_targets(build):
    reply = build / ".cmake/api/v1/reply"
    index = max(reply.glob("index-*.json"), default=None)
    if not index:
        raise ValueError("CMake did not produce a File API index")
    model = read_json(reply / read_json(index)["reply"]["codemodel-v2"]["jsonFile"])
    configs = model["configurations"]
    if len(configs) != 1:
        raise ValueError("use a single-configuration generator such as Ninja or Unix Makefiles")
    return [read_json(reply / item["jsonFile"]) for item in configs[0]["targets"]]


def read_tests(build):
    return json.loads(subprocess.check_output(["ctest", "--show-only=json-v1"], cwd=build))["tests"]


def target_graph(source, build, targets):
    names = {target["id"]: "target:" + target["name"] for target in targets}
    edges = set()
    executables = {}
    for target in targets:
        node = names[target["id"]]
        for item in target.get("sources", []):
            path = source / item["path"]
            if not item.get("isGenerated") and source in path.parents:
                edges.add(("file:" + path.relative_to(source).as_posix(), node))
        for dep in target.get("dependencies", []):
            # File API lists prerequisites. BuildScope walks toward consumers.
            edges.add((names[dep["id"]], node))
        if target["type"] == "EXECUTABLE":
            for artifact in target.get("artifacts", []):
                path = (build / artifact["path"]).resolve()
                executables.setdefault(path, set()).add(node)
    try:
        edges.update(compiler_edges(source, build, targets))
    except (DependencyError, OSError, UnicodeError) as error:
        print(f"Compiler dependency fallback: {error}", file=sys.stderr)
        edges.clear()

    return edges, executables


def validate_name(name):
    if not name or any(char in name for char in "\r\n\t"):
        raise ValueError("names must be nonempty and cannot contain tabs or line breaks")


def quote(node):
    validate_name(node)
    return '"' + node.replace("\\", "\\\\").replace('"', '\\"') + '"'


def select(binary, paths, edges, executables, tests, listing, *, quiet=False):
    names = [test["name"] for test in tests]
    if not names:
        raise ValueError("CTest reported no tests")
    inventory = set(names)
    if len(inventory) != len(names):
        raise ValueError("CTest names must be unique")
    for name in names:
        validate_name(name)
    for test in tests:
        command = test.get("command")
        owners = set()
        if command and Path(command[0]).is_absolute():
            owners = executables.get(Path(command[0]).resolve(), set())
        properties = {p["name"]: p.get("value") for p in test.get("properties", [])}
        deps = properties.get("DEPENDS", [])
        known_deps = isinstance(deps, list) and all(
            isinstance(dep, str) and dep in inventory for dep in deps
        )
        if len(owners) != 1 or not known_deps or "FIXTURES_REQUIRED" in properties:
            # Ambiguous commands, unknown prerequisites and fixtures need the full suite.
            if not quiet:
                print("mode=full")
                print("reason=cannot safely map test " + test["name"])
                for name in sorted(names):
                    print("test:" + name)
            return names
        node = "test:" + test["name"]
        edges.add((next(iter(owners)), node))
        # Selecting a consumer should pull in its prerequisites. A changed
        # prerequisite should also exercise every consumer. CTest owns order.
        for dep in deps:
            edges.add((node, "test:" + dep))
            edges.add(("test:" + dep, node))

    graph = listing.with_name("graph.txt")
    with graph.open("w", encoding="utf-8") as stream:
        for start, end in sorted(edges):
            stream.write(f"{quote(start)} {quote(end)}\n")
    subprocess.run([binary, "--tests-file", listing, graph, *paths], check=True,
                   stdout=subprocess.DEVNULL if quiet else None)
    selected = listing.read_text(encoding="utf-8").rstrip("\n").split("\n")
    if not selected or not set(selected).issubset(names):
        raise ValueError("invalid BuildScope test list")
    return selected


def run_ctest(build, subset):
    command = ["ctest", "--output-on-failure", "--no-tests=error"]
    if subset is not None:
        # Older CTest versions can silently ignore the option and run everything.
        if b"--tests-from-file" not in subprocess.check_output(["ctest", "--help"]):
            raise ValueError("running a subset requires CTest 3.29 or newer")
        command.extend(["--tests-from-file", subset])
    return subprocess.run(command, cwd=build).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-S", "--source", type=Path, required=True)
    parser.add_argument("-B", "--build", type=Path, required=True)
    parser.add_argument("--binary", type=Path, default=ROOT / "build/buildscope")
    parser.add_argument("--base", help="compare this Git revision to the working tree")
    parser.add_argument("--run", action="store_true", help="also execute the selected tests")
    parser.add_argument("--shard-plan", type=Path, help="write a JSON plan for CI workers")
    parser.add_argument("--shards", type=int, help="number of workers, defaults to 2")
    parser.add_argument("--durations", type=Path, help="JSON map of test names to milliseconds")
    parser.add_argument("files", nargs="*", help="changed paths relative to the source directory")
    args = parser.parse_args()
    if bool(args.files) == (args.base is not None):
        parser.error("specify changed files or --base REV")
    if not args.shard_plan and (args.shards is not None or args.durations):
        parser.error("--shards and --durations require --shard-plan")

    def write_plan(chosen, tests):
        if args.shard_plan:
            durations = read_json(args.durations) if args.durations else {}
            count = 2 if args.shards is None else args.shards
            plan = plan_shards(chosen, tests, count, durations)
            args.shard_plan.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

    source, build = args.source.resolve(), args.build.resolve()
    paths = args.files or changed_files(source, args.base)
    if not paths:
        write_plan([], [])
        print("mode=none\nreason=no changes")
        return 0
    for path in paths:
        validate_name(path)
    targets = configure(source, build)
    edges, executables = target_graph(source, build, targets)
    tests = read_tests(build)
    with tempfile.TemporaryDirectory() as directory:
        listing = Path(directory) / "tests.txt"
        chosen = select(args.binary.resolve(), paths, edges, executables, tests, listing)
        print(f"selected={len(chosen)}/{len(tests)}", flush=True)
        write_plan(chosen, tests)
        if args.run:
            return run_ctest(build, listing if len(chosen) < len(tests) else None)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"select_tests: {error}")

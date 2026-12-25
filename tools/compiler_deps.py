"""Read compiler-generated dependencies for CMake Unix Makefiles."""

import re
from pathlib import Path


class DependencyError(ValueError):
    """Dependency metadata is missing or unsupported."""


def parse_depfile(text):
    """Parse a compiler-generated Make dependency rule."""
    text = re.sub(r"\\\r?\n", " ", text)

    lines = [line for line in text.splitlines() if line.strip()]

    if len(lines) != 1 or ":" not in lines[0]:
        raise DependencyError("Unsupported dependency rule")

    _, dependencies = lines[0].split(":", 1)

    tokens = []
    current = []
    escaped = False

    for char in dependencies:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char.isspace():
            if current:
                tokens.append("".join(current))
                current.clear()
        elif char in "$#":
            raise DependencyError("Unsupported Make expression")
        else:
            current.append(char)

    if escaped:
        raise DependencyError("Incomplete escape sequence")

    if current:
        tokens.append("".join(current))

    if not tokens:
        raise DependencyError("Empty dependency rule")

    return tokens


def parse_compile_entries(raw):
    """Separate translation units from CMake link dependency records."""
    entries = re.findall(r'"([^"\\\\]*)"', raw)
    remainder = re.sub(r'"([^"\\\\]*)"', "", raw)

    if remainder.strip() or len(entries) % 4:
        raise DependencyError("Malformed compiler metadata")

    compiled = []

    for index in range(0, len(entries), 4):
        original, obj, kind, depfile = entries[index:index + 4]

        if not original:
            if kind == "gcc" and obj and Path(depfile).name == "link.d":
                continue
            raise DependencyError("Unsupported non-compile dependency")

        if not obj or not depfile or kind != "gcc":
            raise DependencyError("Unsupported compiler dependency")

        compiled.append((original, obj, kind, depfile))

    return compiled


def compiler_edges(source, build, targets):
    """Map compiler-discovered project files to owning targets."""
    source = source.resolve()
    build = build.resolve()

    cache = (build / "CMakeCache.txt").read_text()

    if "CMAKE_GENERATOR:INTERNAL=Unix Makefiles" not in cache.splitlines():
        raise DependencyError("Unsupported CMake generator")

    edges = set()

    for target in targets:
        compiled = [
            item for item in target.get("sources", [])
            if "compileGroupIndex" in item
        ]

        if not compiled:
            continue

        target_dir = (
            build
            / target.get("paths", {}).get("build", ".")
            / "CMakeFiles"
            / (target["name"] + ".dir")
        )

        metadata = target_dir / "DependInfo.cmake"

        if not metadata.is_file():
            raise DependencyError(f"Missing metadata: {metadata}")

        match = re.search(
            r"set\(CMAKE_DEPENDS_DEPENDENCY_FILES\s+(.*?)\)",
            metadata.read_text(),
            re.DOTALL,
        )

        if not match:
            raise DependencyError("Missing compiler dependency entries")

        entries = parse_compile_entries(match.group(1))

        if len(entries) != len(compiled):
            raise DependencyError(
                f"Incomplete compiler metadata: {target['name']}"
            )

        covered = set()

        for original, obj, kind, depfile in entries:

            if kind != "gcc":
                raise DependencyError("Unsupported dependency format")

            original = Path(original).resolve()
            path = (build / depfile).resolve()

            if not path.is_file():
                raise DependencyError(f"Missing dependency file: {path}")

            dependencies = {
                (build / name).resolve()
                for name in parse_depfile(path.read_text())
            }

            if original not in dependencies:
                raise DependencyError("Missing translation unit")

            covered.add(original)

            for dependency in dependencies:
                if source in dependency.parents:
                    relative = dependency.relative_to(source).as_posix()

                    edges.add((
                        "file:" + relative,
                        "target:" + target["name"],
                    ))

        expected = {
            (source / item["path"]).resolve()
            for item in compiled
        }

        if covered != expected:
            raise DependencyError("Incomplete translation unit coverage")

    return edges

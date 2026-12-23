import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BINARY = str(Path(sys.argv.pop(1)).resolve())
GRAPH = Path(__file__).resolve().parents[1] / "examples/dependencies.txt"


class SelectionTests(unittest.TestCase):
    def run_tool(self, *paths, graph=GRAPH):
        result = subprocess.run([BINARY, str(graph), *paths], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        return lines[0], {line.split("\t")[0] for line in lines[1:] if line.startswith("test:")}, result.stdout

    def test_header_changes_transitive_dependents(self):
        mode, tests, output = self.run_tool("include/common.hpp")
        self.assertEqual(mode, "mode=selected")
        self.assertEqual(tests, {"test:app", "test:core"})
        self.assertIn("file:include/common.hpp -> target:core -> target:app -> test:app", output)

    def test_multiple_changes(self):
        mode, tests, _ = self.run_tool("./src/main.cpp", "src/io.cpp")
        self.assertEqual(mode, "mode=selected")
        self.assertEqual(tests, {"test:app", "test:io"})

    def test_unknown_path_selects_all(self):
        mode, tests, output = self.run_tool("src/io.cpp", "CMakeLists.txt")
        self.assertEqual(mode, "mode=full")
        self.assertEqual(tests, {"test:app", "test:core", "test:io"})
        self.assertIn("no test mapping for CMakeLists.txt", output)

    def test_cycle_terminates(self):
        with tempfile.TemporaryDirectory() as directory:
            graph = Path(directory) / "graph.txt"
            graph.write_text("file:x target:a\ntarget:a target:b\ntarget:b target:a\ntarget:b test:one\n")
            mode, tests, _ = self.run_tool("x", graph=graph)
            self.assertEqual(mode, "mode=selected")
            self.assertEqual(tests, {"test:one"})

    def test_unmapped_test_path_selects_all(self):
        with tempfile.TemporaryDirectory() as directory:
            graph = Path(directory) / "graph.txt"
            graph.write_text("file:x target:a\nfile:y target:b\ntarget:b test:one\n")
            mode, tests, _ = self.run_tool("x", graph=graph)
            self.assertEqual(mode, "mode=full")
            self.assertEqual(tests, {"test:one"})

    def test_invalid_graph_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            graph = Path(directory) / "graph.txt"
            graph.write_text("unknown target:a\n")
            result = subprocess.run([BINARY, str(graph), "x"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("invalid edge", result.stderr)

    def test_test_list_uses_exact_names_and_handles_full_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            graph = Path(directory) / "graph.txt"
            listing = Path(directory) / "chosen.txt"
            graph.write_text('"file:unit price.cpp" "test:price [USD]"\nfile:tax.cpp test:tax\n')
            command = [BINARY, "--tests-file", listing, graph, "unit price.cpp"]
            subprocess.run(command, capture_output=True, check=True)
            self.assertEqual(listing.read_text(), "price [USD]\n")
            subprocess.run([*command, "unknown"], capture_output=True, check=True)
            self.assertEqual(listing.read_text(), "price [USD]\ntax\n")

    def test_unwritable_test_list_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([BINARY, "--tests-file", directory, GRAPH, "src/io.cpp"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("cannot write", result.stderr)


if __name__ == "__main__":
    unittest.main()

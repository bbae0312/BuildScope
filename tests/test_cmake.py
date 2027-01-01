"""End-to-end checks against real CMake metadata, Git changes and CTest runs."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(sys.argv.pop(1)).resolve()
CAN_RUN_SUBSET = b"--tests-from-file" in subprocess.check_output(["ctest", "--help"])


class CMakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "shop project"
        self.build = Path(tmp.name) / "shop build"
        shutil.copytree(ROOT / "examples/shop", self.source)

    def select(self, *changes, success=True):
        result = subprocess.run(
            [sys.executable, ROOT / "tools/select_tests.py", "--binary", BINARY,
             "-S", self.source, "-B", self.build, *changes],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        print(result.stderr, file=sys.stderr)
        return result

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.source, check=True, capture_output=True)

    def snapshot(self):
        if not shutil.which("git"):
            self.skipTest("Git unavailable")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "shop baseline")


    def test_shard_plan_keeps_prerequisites_in_one_job(self):
        with (self.source / "CMakeLists.txt").open("a") as file:
            file.write("\nset_tests_properties(checkout PROPERTIES DEPENDS prices)\n")
        timings = self.source.parent / "costs.json"
        timings.write_text('{"prices": 9, "checkout": 4, "postage": 10}')
        plan = self.source.parent / "plan.json"
        args = ["--shards", "2", "--durations", timings, "--shard-plan", plan]
        self.select("src/pricing.cpp", "src/shipping.cpp", *args)
        jobs = json.loads(plan.read_text())["shards"]
        self.assertEqual([j["tests"] for j in jobs], [["checkout", "prices"], ["postage"]])
        self.assertEqual([j["estimated_ms"] for j in jobs], [13, 10])
        self.snapshot()
        self.select("--base", "HEAD", *args)
        self.assertFalse(any(j["tests"] for j in json.loads(plan.read_text())["shards"]))

    def test_unlisted_header_dependency(self):
        header = self.source / "src/hidden.hpp"
        header.write_text("#pragma once\n")

        pricing = self.source / "src/pricing.cpp"
        pricing.write_text(
            '#include "hidden.hpp"\n' + pricing.read_text()
        )

        output = self.select("src/hidden.hpp").stdout

        self.assertIn("mode=selected", output)
        self.assertIn("test:prices", output)
        self.assertIn("test:checkout", output)
        self.assertNotIn("test:postage", output)
        self.assertIn("selected=2/3", output)


    def test_missing_compiler_metadata_forces_full_selection(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import select_tests as scope

        targets = scope.configure(
            self.source, self.build, quiet=True
        )

        depfiles = list(self.build.rglob("*.o.d"))
        self.assertTrue(depfiles)
        depfiles[0].unlink()

        edges, executables = scope.target_graph(
            self.source, self.build, targets
        )

        self.assertEqual(edges, set())

        listing = self.build / "selected.txt"

        selected = scope.select(
            BINARY,
            ["src/pricing.cpp"],
            edges,
            executables,
            scope.read_tests(self.build),
            listing,
            quiet=True,
        )

        self.assertEqual(
            set(selected),
            {"prices", "checkout", "postage"},
        )

    def test_declared_header_reaches_both_consumers(self):
        output = self.select("src/pricing.hpp").stdout
        self.assertIn("file:src/pricing.hpp -> target:checkout_check -> test:checkout", output)
        self.assertIn("test:prices", output)
        self.assertNotIn("test:postage", output)
        self.assertIn("selected=2/3", output)

    def test_artifact_name_and_source_with_spaces(self):
        (self.source / "tests/price.cpp").rename(self.source / "tests/unit price.cpp")
        cmake = self.source / "CMakeLists.txt"
        cmake.write_text(cmake.read_text().replace("tests/price.cpp", '"tests/unit price.cpp"')
                         + "\nset_target_properties(price_check PROPERTIES OUTPUT_NAME cashier)\n")
        output = self.select("tests/unit price.cpp").stdout
        self.assertIn("target:price_check -> test:prices", output)
        self.assertIn("selected=1/3", output)

    def test_unmapped_wrapper_keeps_the_entire_suite(self):
        with (self.source / "CMakeLists.txt").open("a") as file:
            file.write('\nadd_test(NAME script COMMAND "${CMAKE_COMMAND}" -E true)\n')
        output = self.select("tests/checkout.cpp", "--run").stdout
        self.assertIn("mode=full", output)
        self.assertIn("test:script", output)
        self.assertIn("selected=4/4", output)
        self.assertRegex(output, r"Start\s+\d+: script")

    def test_depends_selects_connected_tests_in_either_direction(self):
        with (self.source / "CMakeLists.txt").open("a") as file:
            file.write('\nset_tests_properties(checkout PROPERTIES DEPENDS prices)\n')
        for path in ("tests/price.cpp", "tests/checkout.cpp"):
            with self.subTest(path=path):
                output = self.select(path).stdout
                self.assertIn("mode=selected", output)
                self.assertIn("test:prices", output)
                self.assertIn("test:checkout", output)
                self.assertNotIn("test:postage", output)
                self.assertIn("selected=2/3", output)
        if CAN_RUN_SUBSET:
            output = self.select("tests/checkout.cpp", "--run").stdout
            self.assertRegex(output, r"(?s)Start\s+\d+: prices.*Start\s+\d+: checkout")
            self.assertNotIn("postage", output)

    def test_transitive_depends_keeps_unrelated_test_out(self):
        with (self.source / "CMakeLists.txt").open("a") as file:
            file.write("""
add_test(NAME receipt COMMAND checkout_check)
set_tests_properties(receipt PROPERTIES DEPENDS prices)
set_tests_properties(prices PROPERTIES DEPENDS postage)
""")
        output = self.select("tests/shipping.cpp").stdout
        self.assertIn("test:postage -> test:prices -> test:receipt", output)
        self.assertNotIn("test:checkout", output)
        self.assertIn("selected=3/4", output)

    def test_unknown_prerequisite_keeps_full_suite(self):
        with (self.source / "CMakeLists.txt").open("a") as file:
            file.write('\nset_tests_properties(prices PROPERTIES DEPENDS missing)\n')
        output = self.select("tests/shipping.cpp").stdout
        self.assertIn("mode=full", output)
        self.assertIn("selected=3/3", output)

    def test_git_rename_includes_deleted_path(self):
        (self.source / "obsolete.hpp").write_text("// old header\n")
        self.snapshot()
        self.assertIn("mode=none", self.select("--base", "HEAD").stdout)
        self.git("mv", "obsolete.hpp", "z.hpp")
        output = self.select("--base", "HEAD").stdout
        self.assertIn("no test mapping for obsolete.hpp", output)
        self.assertIn("selected=3/3", output)

    def test_git_untracked_file_forces_full_selection(self):
        self.snapshot()
        (self.source / "new data.txt").touch()
        result = self.select("--base", "HEAD")
        self.assertIn("no test mapping for new data.txt", result.stdout)
        self.assertIn("selected=3/3", result.stdout)

    def test_pricing_regression_matches_full_run(self):
        self.snapshot()
        price = self.source / "src/pricing.cpp"
        price.write_text(price.read_text().replace("unit_cents * quantity", "unit_cents * quantity + 1"))
        selected = self.select("--base", "HEAD", "--run", success=False)
        self.assertIn("selected=2/3", selected.stdout)
        if not CAN_RUN_SUBSET:
            self.assertIn("CTest 3.29", selected.stderr)
            return
        self.assertNotIn("postage", selected.stdout)

        def failed_tests():
            log = self.build / "Testing/Temporary/LastTestsFailed.log"
            return {line.split(":", 1)[1] for line in log.read_text().splitlines()}

        failures = failed_tests()
        self.assertEqual(failures, {"prices", "checkout"})
        full = subprocess.run(["ctest", "--output-on-failure"], cwd=self.build,
                              capture_output=True, text=True)
        self.assertIn("postage", full.stdout)
        self.assertEqual(selected.returncode, full.returncode)
        self.assertEqual(failed_tests(), failures)


if __name__ == "__main__":
    unittest.main()

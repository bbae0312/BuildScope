import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(sys.argv.pop(1)).resolve()
sys.path.insert(0, str(ROOT / "tools"))
import benchmark


class BenchmarkTests(unittest.TestCase):
    def test_equal_counts_can_hide_a_missed_failure(self):
        outcome = benchmark.compare_failures({"prices.3"}, {"postage.1"})
        self.assertEqual(outcome["missed_failures"], ["prices.3"])
        self.assertEqual(outcome["extra_failures"], ["postage.1"])

    @unittest.skipUnless(shutil.which("git") and
                         b"--tests-from-file" in subprocess.check_output(["ctest", "--help"]),
                         "requires Git and CTest 3.29+")
    def test_shop(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            subprocess.run([sys.executable, ROOT / "tools/benchmark.py", "--binary", BINARY,
                            "--repeat", "1", "--out", report], check=True)
            rows = json.loads(report.read_text())["scenarios"]
        pricing = {"prices.3", "checkout.bulk.3", "checkout.cart.3"}
        shipping = {"postage.50", "checkout.bulk.50"}
        for name, size, failures in [("pricing", 150, pricing), ("shipping", 150, shipping),
                                     ("both", 200, pricing | shipping), ("unmapped", 200, set())]:
            with self.subTest(name=name):
                row = rows[name]
                self.assertEqual(row["total"], 200)
                self.assertEqual(row["selected"], size)
                self.assertEqual(row["full_failures"], sorted(failures))
                self.assertEqual(row["missed_failures"], [])
                self.assertEqual(row["extra_failures"], [])
                self.assertEqual(len(row["samples_ms"]), 1)
                self.assertGreater(row["median_ms"]["full_ctest"], 0)


if __name__ == "__main__":
    unittest.main()

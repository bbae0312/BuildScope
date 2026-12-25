import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "tools")
)

from compiler_deps import parse_depfile, DependencyError


class DependencyParserTests(unittest.TestCase):

    def test_single_dependency(self):
        self.assertEqual(
            parse_depfile("main.o: main.cpp"),
            ["main.cpp"],
        )

    def test_multiple_dependencies(self):
        self.assertEqual(
            parse_depfile("main.o: main.cpp config.hpp"),
            ["main.cpp", "config.hpp"],
        )

    def test_line_continuation(self):
        text = "main.o: main.cpp \\\n config.hpp"
        self.assertEqual(
            parse_depfile(text),
            ["main.cpp", "config.hpp"],
        )

    def test_escaped_spaces(self):
        self.assertEqual(
            parse_depfile(r"main.o: unit\ price.cpp"),
            ["unit price.cpp"],
        )

    def test_empty_dependencies(self):
        with self.assertRaises(DependencyError):
            parse_depfile("main.o:")

    def test_missing_separator(self):
        with self.assertRaises(DependencyError):
            parse_depfile("main.o main.cpp")

    def test_unsupported_make_expression(self):
        with self.assertRaises(DependencyError):
            parse_depfile("main.o: $(SOURCE)")

    def test_incomplete_escape(self):
        with self.assertRaises(DependencyError):
            parse_depfile("main.o: main.cpp\\")

    def test_multiple_rules(self):
        with self.assertRaises(DependencyError):
            parse_depfile("main.o: main.cpp\nother.o: other.cpp")


if __name__ == "__main__":
    unittest.main()

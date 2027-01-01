import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from shards import plan_shards


def entry(name, **props):
    return {"name": name, "properties": [
        {"name": key, "value": value} for key, value in props.items()
    ]}


class ShardTests(unittest.TestCase):
    def test_largest_group_first_and_reproducible_ties(self):
        tests = [entry(t) for t in "abcd"]
        costs = dict(a=8, b=7, c=6, d=5)
        plan = plan_shards("abcd", tests, 2, costs)
        self.assertEqual(plan, plan_shards("dcba", tests[::-1], 2, costs))
        self.assertEqual([s["estimated_ms"] for s in plan["shards"]], [13, 13])
        self.assertEqual([s["tests"] for s in plan["shards"]], [["a", "d"], ["b", "c"]])
        tied = plan_shards("cba", tests, 2, {})
        self.assertEqual([s["tests"] for s in tied["shards"]], [["a", "c"], ["b"]])

    def test_transitive_group_with_shared_dependency(self):
        tests = [entry("a", DEPENDS=["b"]), entry("b", DEPENDS=["c"]),
                 entry("c"), entry("d", DEPENDS=["b"]), entry("e")]
        shards = plan_shards("abcde", tests, 3, {"e": 3})["shards"]
        self.assertEqual([s["tests"] for s in shards], [list("abcd"), ["e"], []])

    def test_single_worker_for_unresolved_or_shared_resources(self):
        for props in [dict(DEPENDS=["missing"]), dict(DEPENDS="b"),
                      dict(FIXTURES_SETUP=["f"]), dict(RUN_SERIAL=True),
                      dict(RESOURCE_LOCK=["gpu"]), dict(RESOURCE_GROUPS=["g"])]:
            plan = plan_shards("ab", [entry("a", **props), entry("b")], 2, {})
            self.assertTrue(plan["fallback"])
            self.assertEqual([s["tests"] for s in plan["shards"]], [["a", "b"], []])

    def test_empty_selection_and_invalid_inputs(self):
        self.assertEqual(plan_shards([], [], 1, {})["shards"][0]["tests"], [])
        for n in (0, 257, True):
            with self.assertRaises(ValueError):
                plan_shards([], [], n, {})
        for bad in ([], {"a": True}, {"b": -1}, {"c": 1.1}):
            with self.assertRaises(ValueError):
                plan_shards([], [], 1, bad)


if __name__ == "__main__":
    unittest.main()

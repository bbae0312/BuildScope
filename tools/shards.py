"""Plan independent CTest jobs without separating prerequisites."""
import heapq


def _components(graph):
    seen = set()
    for root in sorted(graph):
        if root in seen:
            continue
        stack = [root]
        seen.add(root)
        group = []
        while stack:
            node = stack.pop()
            group.append(node)
            for other in graph[node]:
                if other not in seen:
                    stack.append(other)
                    seen.add(other)
        yield sorted(group)


def plan_shards(selected, tests, count, durations):
    """Return a stable assignment. CTest still controls order within each job."""
    if type(count) is not int or not 1 <= count <= 256:
        raise ValueError("shard count must be between 1 and 256")
    if not isinstance(durations, dict) or any(
        type(ms) is not int or ms <= 0 for ms in durations.values()
    ):
        raise ValueError("durations must map test names to positive integer milliseconds")

    graph = {name: set() for name in selected}
    inventory = {test["name"] for test in tests}
    if not graph.keys() <= inventory:
        raise ValueError("selected test missing from CTest inventory")
    fallback = None
    for test in tests:
        name = test["name"]
        if name not in graph:
            continue
        for prop in test.get("properties", []):
            key = prop["name"]
            if key.startswith("FIXTURES_") or key in {
                "RESOURCE_LOCK", "RESOURCE_GROUPS", "RUN_SERIAL"
            }:
                fallback = "CTest coordination required"
            if key != "DEPENDS":
                continue
            deps = prop.get("value")
            if not isinstance(deps, list) or not all(
                isinstance(dep, str) and dep in graph for dep in deps
            ):
                fallback = "unresolved prerequisite"
                continue
            for dep in deps:
                graph[name].add(dep)
                graph[dep].add(name)

    groups = [sorted(graph)] if fallback else _components(graph)
    jobs = [(sum(durations.get(t, 1) for t in group), group) for group in groups]
    shards = [{"index": i, "estimated_ms": 0, "tests": []} for i in range(count)]
    queue = [(0, i) for i in range(count)]
    for weight, group in sorted(jobs, key=lambda job: (-job[0], job[1])):
        load, index = heapq.heappop(queue)
        shards[index]["tests"].extend(group)
        shards[index]["estimated_ms"] = load + weight
        heapq.heappush(queue, (load + weight, index))
    return {"fallback": fallback, "shards": shards}

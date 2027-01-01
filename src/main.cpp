#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <queue>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>
#include <unordered_map>
#include <limits>

using NodeId = std::size_t;
constexpr NodeId invalid_id = std::numeric_limits<NodeId>::max();

struct Graph {
    std::unordered_map<std::string, NodeId> ids;
    std::vector<std::string> names;
    std::vector<std::vector<NodeId>> forward;
    std::vector<std::vector<NodeId>> reverse;

    NodeId intern(const std::string& name) {
        auto found = ids.find(name);
        if (found != ids.end()) return found->second;

        NodeId id = names.size();
        ids.emplace(name, id);
        names.push_back(name);
        forward.emplace_back();
        reverse.emplace_back();
        return id;
    }

    void add_edge(const std::string& from, const std::string& to) {
        NodeId a = intern(from);
        NodeId b = intern(to);
        forward[a].push_back(b);
        reverse[b].push_back(a);
    }

    void finalize() {
        for (auto& neighbors : forward) {
            std::sort(neighbors.begin(), neighbors.end(),
                [this](NodeId a, NodeId b) {
                    return names[a] < names[b];
                });
            neighbors.erase(
                std::unique(neighbors.begin(), neighbors.end()),
                neighbors.end());
        }

        for (auto& neighbors : reverse) {
            std::sort(neighbors.begin(), neighbors.end());
            neighbors.erase(
                std::unique(neighbors.begin(), neighbors.end()),
                neighbors.end());
        }
    }
};
constexpr std::string_view test_prefix = "test:";

bool starts_with(std::string_view s, std::string_view prefix) {
    return s.compare(0, prefix.size(), prefix) == 0;
}

bool valid_node(const std::string& node) {
    constexpr std::string_view prefixes[] = {"file:", "target:", test_prefix};
    for (const auto prefix : prefixes) {
        if (starts_with(node, prefix) && node.size() > prefix.size()) return true;
    }
    return false;
}

// Each row maps a dependency to one dependent, so traversal goes toward tests.
Graph read_graph(const std::string& filename) {
    std::ifstream file(filename);
    if (!file) throw std::runtime_error("cannot open " + filename);
    Graph graph;
    std::string line;
    unsigned number = 0;
    while (std::getline(file, line)) {
        ++number;
        std::istringstream row(line);
        std::string from, to, extra;
        row >> std::ws;
        if (row.eof() || row.peek() == '#') continue;
        if (!(row >> std::quoted(from) >> std::quoted(to)) || (row >> extra) || !valid_node(from) ||
            !valid_node(to) || starts_with(to, "file:") ||
            (starts_with(from, test_prefix) && !starts_with(to, test_prefix))) {
            throw std::runtime_error("invalid edge at line " + std::to_string(number));
        }
        graph.add_edge(from, to);
    }
    graph.finalize();
    return graph;
}

std::vector<bool> can_reach_test(const Graph& graph) {
    std::vector<bool> reachable(graph.names.size(), false);
    std::queue<NodeId> pending;

    for (NodeId id = 0; id < graph.names.size(); ++id) {
        if (starts_with(graph.names[id], test_prefix)) {
            reachable[id] = true;
            pending.push(id);
        }
    }

    while (!pending.empty()) {
        NodeId node = pending.front();
        pending.pop();

        for (NodeId previous : graph.reverse[node]) {
            if (!reachable[previous]) {
                reachable[previous] = true;
                pending.push(previous);
            }
        }
    }

    return reachable;
}

std::map<std::string, std::string> reachable_tests(
    const Graph& graph,
    const std::vector<NodeId>& sources
) {
    std::vector<NodeId> parent(graph.names.size(), invalid_id);
    std::queue<NodeId> pending;
    std::map<std::string, std::string> tests;

    for (NodeId source : sources) {
        if (parent[source] == invalid_id) {
            parent[source] = source;
            pending.push(source);
        }
    }

    while (!pending.empty()) {
        NodeId node = pending.front();
        pending.pop();

        if (starts_with(graph.names[node], test_prefix)) {
            std::vector<NodeId> path;

            for (NodeId current = node;; current = parent[current]) {
                path.push_back(current);
                if (parent[current] == current) break;
            }

            std::reverse(path.begin(), path.end());

            std::string reason;
            for (NodeId id : path) {
                if (!reason.empty()) reason += " -> ";
                reason += graph.names[id];
            }

            tests.emplace(graph.names[node], reason);
        }

        for (NodeId next : graph.forward[node]) {
            if (parent[next] == invalid_id) {
                parent[next] = node;
                pending.push(next);
            }
        }
    }

    return tests;
}

int main(int argc, char** argv) {
    const bool write_list = argc > 1 && std::string(argv[1]) == "--tests-file";
    const int graph_arg = write_list ? 3 : 1;
    if (argc < graph_arg + 2) {
        std::cerr << "Usage: buildscope [--tests-file PATH] GRAPH CHANGED_FILE [CHANGED_FILE ...]\n";
        return 2;
    }
    try {
        const auto graph = read_graph(argv[graph_arg]);
        std::set<std::string> all_tests;

        for (const auto& name : graph.names) {
            if (starts_with(name, test_prefix)) {
                all_tests.insert(name);
            }
        }

        if (all_tests.empty()) {
            throw std::runtime_error("graph has no tests");
        }

        const auto reachable = can_reach_test(graph);
        std::vector<NodeId> sources;
        std::map<std::string, std::string> selected;
        std::string reason;

        for (int i = graph_arg + 1; i < argc; ++i) {
            const auto path = std::filesystem::path(argv[i])
                .lexically_normal().generic_string();

            auto found = graph.ids.find("file:" + path);

            if (found == graph.ids.end() ||
                !reachable[found->second]) {
                reason = "no test mapping for " + path;
                break;
            }

            sources.push_back(found->second);
        }

        if (reason.empty()) {
            selected = reachable_tests(graph, sources);
        } else {
            for (const auto& test : all_tests) {
                selected.emplace(test, "");
            }
        }

        if (write_list) {
            std::ofstream out(argv[2]);
            for (const auto& entry : selected) out << entry.first.substr(test_prefix.size()) << '\n';
            out.close();
            if (!out) throw std::runtime_error("cannot write " + std::string(argv[2]));
        }
        if (reason.empty()) std::cout << "mode=selected\n";
        else std::cout << "mode=full\nreason=" << reason << '\n';
        for (const auto& [test, path] : selected) {
            std::cout << test;
            if (!path.empty()) std::cout << '\t' << path;
            std::cout << '\n';
        }
    } catch (const std::exception& error) {
        std::cerr << "buildscope: " << error.what() << '\n';
        return 2;
    }
}

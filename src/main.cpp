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

using Graph = std::map<std::string, std::set<std::string>>;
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
            !valid_node(to) || starts_with(from, test_prefix) || starts_with(to, "file:")) {
            throw std::runtime_error("invalid edge at line " + std::to_string(number));
        }
        graph[from].insert(to);
        graph.try_emplace(to);
    }
    return graph;
}

std::map<std::string, std::string> reachable_tests(const Graph& graph, const std::string& start) {
    std::map<std::string, std::string> parent, tests;
    if (graph.count(start) == 0) return tests;
    std::queue<std::string> pending;
    pending.push(start);
    parent[start] = "";
    while (!pending.empty()) {
        auto node = pending.front();
        pending.pop();
        if (starts_with(node, test_prefix)) {
            std::vector<std::string> path;
            for (auto n = node; !n.empty(); n = parent.at(n)) path.push_back(n);
            std::reverse(path.begin(), path.end());
            std::string reason;
            for (const auto& item : path) {
                if (!reason.empty()) reason += " -> ";
                reason += item;
            }
            tests[node] = reason;
        }
        for (const auto& next : graph.at(node)) {
            if (parent.emplace(next, node).second) pending.push(next);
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
        for (const auto& entry : graph) {
            if (starts_with(entry.first, test_prefix)) all_tests.insert(entry.first);
        }
        if (all_tests.empty()) throw std::runtime_error("graph has no tests");
        std::map<std::string, std::string> selected;
        std::string reason;
        for (int i = graph_arg + 1; i < argc; ++i) {
            const auto path = std::filesystem::path(argv[i]).lexically_normal().generic_string();
            const auto tests = reachable_tests(graph, "file:" + path);
            if (tests.empty()) {
                reason = "no test mapping for " + path;
                selected.clear();
                for (const auto& test : all_tests) selected.emplace(test, "");
                break;
            }
            selected.insert(tests.begin(), tests.end());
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

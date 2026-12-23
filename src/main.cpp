#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <queue>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using Graph = std::map<std::string, std::set<std::string>>;

bool starts_with(const std::string& s, const std::string& prefix) {
    return s.compare(0, prefix.size(), prefix) == 0;
}

bool valid_node(const std::string& node) {
    for (const std::string prefix : {"file:", "target:", "test:"}) {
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
        if (!(row >> from) || starts_with(from, "#")) continue;
        if (!(row >> to) || (row >> extra) || !valid_node(from) ||
            !valid_node(to) || starts_with(from, "test:") || starts_with(to, "file:")) {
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
        if (starts_with(node, "test:")) {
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
    if (argc < 3) {
        std::cerr << "Usage: buildscope GRAPH CHANGED_FILE [CHANGED_FILE ...]\n";
        return 2;
    }
    try {
        const auto graph = read_graph(argv[1]);
        std::set<std::string> all_tests;
        for (const auto& entry : graph) {
            if (starts_with(entry.first, "test:")) all_tests.insert(entry.first);
        }
        if (all_tests.empty()) throw std::runtime_error("graph has no tests");
        std::map<std::string, std::string> selected;
        for (int i = 2; i < argc; ++i) {
            const auto path = std::filesystem::path(argv[i]).lexically_normal().generic_string();
            const auto tests = reachable_tests(graph, "file:" + path);
            if (tests.empty()) {
                std::cout << "mode=full\nreason=no test mapping for " << path << '\n';
                for (const auto& test : all_tests) std::cout << test << '\n';
                return 0;
            }
            selected.insert(tests.begin(), tests.end());
        }
        std::cout << "mode=selected\n";
        for (const auto& entry : selected) std::cout << entry.first << '\t' << entry.second << '\n';
    } catch (const std::exception& error) {
        std::cerr << "buildscope: " << error.what() << '\n';
        return 2;
    }
}

#include <cstdlib>
#include "pricing.hpp"

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    return subtotal(1500, std::atoi(argv[1])) == std::atoi(argv[2]) ? 0 : 1;
}

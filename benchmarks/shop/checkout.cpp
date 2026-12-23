#include <cstdlib>
#include "pricing.hpp"
#include "shipping.hpp"

int main(int argc, char** argv) {
    if (argc != 4) return 2;
    const int actual = subtotal(std::atoi(argv[1]), std::atoi(argv[2]));
    const int expected = std::atoi(argv[3]);
    const int total = expected + (expected < 5000 ? 500 : 0);
    return actual + shipping_fee(actual) == total ? 0 : 1;
}

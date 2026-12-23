#include <cstdlib>
#include "shipping.hpp"

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    const int amount = std::atoi(argv[1]);
    return shipping_fee(amount) == (amount < 5000 ? 500 : 0) ? 0 : 1;
}

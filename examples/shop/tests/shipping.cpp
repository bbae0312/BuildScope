#include "shipping.hpp"

int main() {
    return shipping_fee(4999) == 500 && shipping_fee(5000) == 0 ? 0 : 1;
}

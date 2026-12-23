#include "pricing.hpp"
#include "shipping.hpp"

int main() {
    const int amount = subtotal(1500, 3);
    return amount + shipping_fee(amount) == 5000 ? 0 : 1;
}

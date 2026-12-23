#include "shipping.hpp"

int shipping_fee(int subtotal_cents) {
    return subtotal_cents >= 5000 ? 0 : 500;
}

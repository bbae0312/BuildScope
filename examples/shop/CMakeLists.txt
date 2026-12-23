cmake_minimum_required(VERSION 3.16)
project(Shop LANGUAGES CXX)
enable_testing()

add_library(pricing STATIC src/pricing.cpp src/pricing.hpp)
target_include_directories(pricing PUBLIC src)
add_library(shipping STATIC src/shipping.cpp src/shipping.hpp)
target_include_directories(shipping PUBLIC src)

add_executable(price_check tests/price.cpp)
target_link_libraries(price_check PRIVATE pricing)
add_test(NAME prices COMMAND price_check)

add_executable(shipping_check tests/shipping.cpp)
target_link_libraries(shipping_check PRIVATE shipping)
add_test(NAME postage COMMAND shipping_check)

add_executable(checkout_check tests/checkout.cpp)
target_link_libraries(checkout_check PRIVATE pricing shipping)
add_test(NAME checkout COMMAND checkout_check)

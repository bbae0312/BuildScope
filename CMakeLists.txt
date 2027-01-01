cmake_minimum_required(VERSION 3.16)
project(BuildScope LANGUAGES CXX)

add_executable(buildscope src/main.cpp)
target_compile_features(buildscope PRIVATE cxx_std_17)

include(CTest)
if(BUILD_TESTING)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_test(NAME cli_selection
             COMMAND "${Python3_EXECUTABLE}"
                     "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_cli.py"
                     "$<TARGET_FILE:buildscope>")
    add_test(NAME cmake_selection
             COMMAND "${Python3_EXECUTABLE}"
                     "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_cmake.py"
                     "$<TARGET_FILE:buildscope>")
    add_test(NAME compiler_dependencies
             COMMAND "${Python3_EXECUTABLE}"
                     "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_compiler_deps.py")
    add_test(NAME shard_planning
             COMMAND "${Python3_EXECUTABLE}"
                     "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_shards.py")
    add_test(NAME selection_benchmark
             COMMAND "${Python3_EXECUTABLE}"
                     "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_benchmark.py"
                     "$<TARGET_FILE:buildscope>")
endif()

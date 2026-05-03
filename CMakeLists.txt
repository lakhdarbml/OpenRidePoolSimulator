cmake_minimum_required(VERSION 3.16)
project(OpenRidepoolSimulator CXX C)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# ─── Find HiGHS (replaces MOSEK) ───────────────────────────────────────────
find_package(PkgConfig REQUIRED)
pkg_check_modules(HIGHS REQUIRED highs)

# ─── Find Boost (string algorithms only) ───────────────────────────────────
find_package(Boost REQUIRED)

# ─── Source files ───────────────────────────────────────────────────────────
set(SOURCES
    src/main.cpp
    src/baselines.cpp
    src/buffer.cpp
    src/conflict_resolution.cpp
    src/cta.cpp
    src/csvreader.cpp
    src/formatting.cpp
    src/generator.cpp
    src/network.cpp
    src/rebalance.cpp
    src/routeplanner.cpp
    src/settings.cpp
    src/shareability.cpp
    src/simulator.cpp
    src/vehicle.cpp
    src/algorithms/ilp_common.cpp
    src/algorithms/ilp_full.cpp
)

# ─── Build the executable ──────────────────────────────────────────────────
add_executable(prog ${SOURCES})

target_include_directories(prog PRIVATE
    ${CMAKE_SOURCE_DIR}/headers
    ${HIGHS_INCLUDE_DIRS}
    ${Boost_INCLUDE_DIRS}
)

target_link_libraries(prog PRIVATE
    ${HIGHS_LIBRARIES}
    ${Boost_LIBRARIES}
)



target_compile_definitions(prog PRIVATE
    USE_HIGHS=1
)

# ─── Compiler flags ────────────────────────────────────────────────────────
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(prog PRIVATE -O2 -Wall)
endif()

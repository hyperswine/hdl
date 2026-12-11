// Board harness for wcet_manifest.py. Preloads SDRAM with the program's SDRAM
// image, runs the system from reset until the program writes its completion
// word, then prints the mcycle deltas the program stored.
// Usage: wcet-sim ram.bin results-address result-count done-address
#include "system.cc"
#include "sdram_model.h"
#include <cstdio>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>

static constexpr uint32_t sdramBase = 0x80000000u, doneMark = 0x600dcafeu;

static size_t word(const char *addr) { return (std::stoul(addr, nullptr, 0) - sdramBase) / 4; }

int main(int argc, char **argv) {
    if (argc != 5) throw std::runtime_error("usage: wcet-sim ram.bin results-address result-count done-address");
    cxxrtl_design::p_system d;
    Sdram ram;
    std::ifstream in(argv[1], std::ios::binary);
    if (!in) throw std::runtime_error(argv[1]);
    std::vector<char> bytes((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    for (size_t i = 0; i < bytes.size(); ++i)
        ram.words.at(i / 4) |= uint32_t(uint8_t(bytes[i])) << (8 * (i % 4));
    size_t results = word(argv[2]), count = std::stoul(argv[3]), done = word(argv[4]);
    for (long cycle = 0; cycle < 4000000L * (CLOCK_MHZ / 27); ++cycle) {
        d.p_clk.set(false); d.p_rst.set(cycle < 4); d.step();
        d.p_clk.set(true); d.step();
        d.step(); // settle registered pin outputs before the shifted SDR edge
        if (cycle >= 4) ram.edge(d);
        if (cycle % 64 == 0 && ram.words[done] == doneMark) {
            std::printf("clocks %ld refreshes %u\n", cycle, ram.refreshes);
            for (size_t i = 0; i < count; ++i) std::printf("result %zu %u\n", i, ram.words[results + i]);
            return 0;
        }
    }
    throw std::runtime_error("timeout; LED " + std::to_string(d.p_led.get<unsigned>()));
}

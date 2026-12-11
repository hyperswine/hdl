// Counter carry and reset checks on the generated core. The core sees a
// wait-state memory that acknowledges every fifth clock, as in cpu_sim.cc.
// The 64-bit counters cannot be run to 2^32 in simulation, so the testbench
// presets the low halves near 0xFFFFFFFF and checks the carry into the high half.
#include "cpu.cc"
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

static cxxrtl_design::p_rv32imac d;
static std::vector<uint32_t> rom(2048), ram(1 << 21);
static int cycle = 0;
static int failures = 0;

#define CYC d.i_flatten_5c_control_2e__24_state__mcycle
#define CYCH d.i_flatten_5c_control_2e__24_state__mcycleh
#define RET d.i_flatten_5c_control_2e__24_state__minstret
#define RETH d.i_flatten_5c_control_2e__24_state__minstreth
#define STAGE d.i_flatten_5c_control_2e__24_state__stage

static void half(bool reset) {
    d.p_clk.set(false); d.p_rst.set(reset); d.step();
    unsigned addr = d.p_bus__addr.get<unsigned>();
    bool boot = addr < 8192, mem = (addr >> 23) == 256, io = addr == 0x10000000;
    bool wr = d.p_bus__write.get<bool>(), ack = cycle % 5 == 2 && d.p_bus__valid.get<bool>();
    auto word = (addr >> 2) & 0x1fffff;
    d.p_ack.set(ack); d.p_fault.set((!boot && !mem && !io) || (wr && boot));
    d.p_rdata.set(boot ? rom[word] : mem ? ram[word] : 0u); d.step();
    if (ack && wr && mem) {
        unsigned data = d.p_bus__wdata.get<unsigned>();
        for (unsigned lane = 0; lane < 4; ++lane) {
            auto mask = 255u << (8 * lane);
            if (d.p_bus__mask.get<unsigned>() & (1u << lane)) ram[word] = (ram[word] & ~mask) | (data & mask);
        }
    }
    d.p_clk.set(true); d.step();
    ++cycle;
}

static void check(bool ok, const std::string &what) {
    std::printf("%s %s\n", ok ? "ok  " : "FAIL", what.c_str());
    if (!ok) ++failures;
}

static unsigned long long cyc64() { return ((unsigned long long)CYCH.get<unsigned>() << 32) | CYC.get<unsigned>(); }
static unsigned long long ret64() { return ((unsigned long long)RETH.get<unsigned>() << 32) | RET.get<unsigned>(); }

int main(int argc, char **argv) {
    std::ifstream in(argv[1]);
    if (!in) throw std::runtime_error(argv[1]);
    size_t n = 0;
    for (std::string line; std::getline(in, line);) rom.at(n++) = std::stoul(line, nullptr, 16);

    // Reset holds every counter at zero.
    for (int i = 0; i < 4; ++i) half(true);
    check(cyc64() == 0 && ret64() == 0, "counters are zero while reset is asserted");
    unsigned long long released = 0;
    // Step until well past reset, counting clocks since reset release.
    unsigned long long clocks = 0;
    for (int i = 0; i < 40; ++i) { half(false); ++clocks; }
    check(cyc64() == clocks, "mcycle counts one per clock since reset release (" + std::to_string(cyc64()) + " after " + std::to_string(clocks) + ")");
    check(ret64() > 0, "minstret has counted retired instructions (" + std::to_string(ret64()) + ")");

    // mcycle carry: preset the low half to 0xFFFFFFFD and the high half to 5.
    CYC.set<unsigned>(0xFFFFFFFDu); CYCH.set<unsigned>(5u);
    half(false);
    check(CYC.get<unsigned>() == 0xFFFFFFFEu && CYCH.get<unsigned>() == 5u, "mcycle increments without carry below 0xFFFFFFFF");
    half(false);
    check(CYC.get<unsigned>() == 0xFFFFFFFFu && CYCH.get<unsigned>() == 5u, "mcycle reaches 0xFFFFFFFF");
    half(false);
    check(CYC.get<unsigned>() == 0u && CYCH.get<unsigned>() == 6u, "mcycle wraps to 0 and carries into mcycleh");
    half(false);
    check(CYC.get<unsigned>() == 1u && CYCH.get<unsigned>() == 6u, "mcycle continues after the carry");

    // minstret carry: preset to 0xFFFFFFFE, high half 9, and watch retirements.
    RET.set<unsigned>(0xFFFFFFFEu); RETH.set<unsigned>(9u);
    half(false); // a preset becomes visible on the next clock
    check(RET.get<unsigned>() == 0xFFFFFFFEu && RETH.get<unsigned>() == 9u, "minstret preset applied");
    unsigned long long before = ret64();
    unsigned seen = 0;
    bool carried = false, clean = true;
    for (int i = 0; i < 400 && seen < 3; ++i) {
        unsigned long long prev = ret64();
        half(false);
        unsigned long long now = ret64();
        if (now != prev) {
            ++seen;
            std::printf("     minstret %llx -> %llx\n", prev, now);
            if (now != prev + 1) clean = false;
            if (prev == 0xFFFFFFFFULL + (9ULL << 32) && now == (10ULL << 32)) carried = true;
        }
    }
    check(seen == 3 && clean, "minstret advances by exactly one per retirement across the carry");
    check(carried, "minstret wraps to 0 and carries into minstreth");
    (void)before; (void)released;

    // Reset clears counters that are nonzero.
    CYC.set<unsigned>(123u); CYCH.set<unsigned>(4u); RET.set<unsigned>(55u); RETH.set<unsigned>(6u);
    half(true);
    check(cyc64() == 0 && ret64() == 0, "reset clears mcycle, mcycleh, minstret and minstreth");
    half(true);
    check(cyc64() == 0 && ret64() == 0, "counters stay zero while reset stays asserted");
    clocks = 0;
    for (int i = 0; i < 10; ++i) { half(false); ++clocks; }
    check(cyc64() == clocks, "mcycle restarts from zero after reset");

    if (failures) { std::printf("FAIL counter carry (%d)\n", failures); return 1; }
    std::puts("PASS counter carry and reset");
    return 0;
}

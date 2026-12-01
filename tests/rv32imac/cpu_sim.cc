// Word bus harness for the ISA and trap suites. Acknowledge every fifth clock.
#include "cpu.cc"
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

static void read_hex(const char *path, std::vector<uint32_t> &words) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error(path);
    size_t n = 0;
    for (std::string line; std::getline(in,line);)
        words.at(n++) = std::stoul(line,nullptr,16);
}

int main(int argc, char **argv) {
    cxxrtl_design::p_rv32imac d;
    std::vector<uint32_t> rom(2048), ram(1 << 21);
    int cause = -1;
    read_hex("boot.hex",rom);
    if (argc > 1) {
        read_hex(argv[1],ram);
        rom[0] = 0x800002b7; rom[1] = 0x00028067;
    }
    if (argc > 2) cause = std::stoi(argv[2]);
    for (int cycle = 0; cycle < 250000; ++cycle) {
        d.p_clk.set(false); d.p_rst.set(cycle < 4); d.step();
        unsigned addr = d.p_bus__addr.get<unsigned>();
        bool boot = addr < 8192, mem = (addr >> 23) == 256, io = addr == 0x10000000;
        bool wr = d.p_bus__write.get<bool>(), ack = cycle % 5 == 2 && d.p_bus__valid.get<bool>();
        auto word = (addr >> 2) & 0x1fffff;
        d.p_ack.set(ack); d.p_fault.set((!boot && !mem && !io) || (wr && boot));
        d.p_rdata.set(boot ? rom[word] : mem ? ram[word] : 0u); d.step();
        if (ack && wr && (mem || io)) {
            unsigned data = d.p_bus__wdata.get<unsigned>();
            if (io) {
                if (cause != -1 || data != 0x5a) throw std::runtime_error("test failure status " + std::to_string(data));
                std::puts("PASS core CXXRTL"); return 0;
            }
            for (unsigned lane=0;lane<4;++lane) {
                auto mask=255u << (8*lane);
                if (d.p_bus__mask.get<unsigned>() & (1u<<lane)) ram[word] = (ram[word]&~mask)|(data&mask);
            }
        }
        if (d.p_halted.get<bool>()) {
            unsigned actual = d.p_trap__cause.get<unsigned>();
            if (int(actual) != cause) throw std::runtime_error("unexpected trap " + std::to_string(actual));
            std::printf("PASS expected trap %u at %08x\n",actual,d.p_pc.get<unsigned>()); return 0;
        }
        d.p_clk.set(true); d.step();
    }
    throw std::runtime_error("core timeout");
}

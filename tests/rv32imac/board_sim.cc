// Backend-independent device model: on-chip controller drives SDR commands,
// bank/row/column, DQM and DQ. Sample each command on the shifted SDR clock.
#include "system.cc"
#include <array>
#include <cstdio>
#include <stdexcept>
#include <vector>

struct Sdram {
    std::vector<uint32_t> words = std::vector<uint32_t>(1 << 21);
    std::array<uint32_t, 4> row{};
    std::array<bool, 4> open{};
    int read1 = -1, read2 = -1;
    bool precharged = false, configured = false;
    unsigned refreshes = 0;
    void edge(cxxrtl_design::p_system &d) {
        unsigned cmd = (d.p_O__sdram__ras__n.get<unsigned>() << 2)
                     | (d.p_O__sdram__cas__n.get<unsigned>() << 1)
                     | d.p_O__sdram__wen__n.get<unsigned>();
        auto bank = d.p_O__sdram__ba.get<unsigned>();
        auto addr = d.p_O__sdram__addr.get<unsigned>();
        auto word = (bank << 19) | (row[bank] << 8) | (addr & 255);
        bool drive = d.p_dq__drive.get<bool>();
        if (drive != (cmd == 4)) throw std::runtime_error("incorrect DQ output enable");
        d.p_dq__in.set(read2 < 0 ? 0xbaadf00du : words[read2]);
        read2 = read1;
        read1 = -1;
        switch (cmd) {
        case 7: break; // NOP
        case 2: precharged = (addr & 1024) != 0; break;
        case 1: ++refreshes; break;
        case 0:
            if (!precharged || refreshes < 2 || addr != 32 || bank != 0)
                throw std::runtime_error("invalid SDR initialization");
            configured = true;
            break;
        case 3:
            if (!configured || open[bank]) throw std::runtime_error("invalid ACTIVATE");
            row[bank] = addr;
            open[bank] = true;
            break;
        case 4: case 5:
            if (!open[bank] || !(addr & 1024)) throw std::runtime_error("invalid column access");
            open[bank] = false;
            if (cmd == 5) read1 = word;
            else {
                auto data = d.p_dq__out.get<unsigned>();
                auto mask = d.p_O__sdram__dqm.get<unsigned>();
                for (unsigned lane = 0; lane < 4; ++lane) {
                    unsigned bits = 255u << (lane * 8);
                    if (!(mask & (1u << lane))) words[word] = (words[word] & ~bits) | (data & bits);
                }
            }
            break;
        default: throw std::runtime_error("unexpected SDR command");
        }
    }
};

int main() {
    cxxrtl_design::p_system d;
    Sdram ram;
    constexpr int baudClocks = (CLOCK_MHZ * 1000000 + 57600) / 115200;
    constexpr int firstSample = baudClocks * 3 / 2;
    int start = -1;
    unsigned byte = 0;
    for (int cycle = 0; cycle < 2200000 * (CLOCK_MHZ / 27); ++cycle) {
        d.p_clk.set(false); d.p_rst.set(cycle < 4); d.step();
        d.p_clk.set(true); d.step();
        d.step(); // settle registered pin outputs before the shifted SDR edge
        if (cycle >= 4) ram.edge(d);
        bool tx = d.p_uart__tx.get<bool>();
        if (cycle > 4 && start < 0 && !tx) start = cycle;
        if (start < 0) continue;
        int elapsed = cycle - start;
        if (elapsed >= firstSample && (elapsed - firstSample) % baudClocks == 0) {
            int bit = (elapsed - firstSample) / baudClocks;
            if (bit < 8) byte |= unsigned(tx) << bit;
            else {
                if (!tx || byte != 0x5a || ram.refreshes <= 2)
                    throw std::runtime_error("UART/SDRAM boot diagnostic failed, byte " + std::to_string(byte) + " LED " + std::to_string(d.p_led.get<unsigned>()) + " stop " + std::to_string(tx));
                std::printf("PASS board CXXRTL UART 0x%02x in %d clocks\n", byte, cycle);
                return 0;
            }
        }
    }
    throw std::runtime_error("UART timeout");
}

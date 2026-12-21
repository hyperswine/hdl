// Backend-independent device model: on-chip controller drives SDR commands,
// bank/row/column, DQM and DQ. Sample each command on the shifted SDR clock.
// Include after system.cc; the board harnesses share it.
#pragma once
#include <array>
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

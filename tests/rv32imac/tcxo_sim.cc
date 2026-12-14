#include "system.cc"
#include "sdram_model.h"
#include <cstdint>
#include <cstdio>
#include <stdexcept>

int main() {
    cxxrtl_design::p_system d;
    Sdram ram;
    struct Frame { uint64_t tx, rx; int bits; };
    const Frame frames[] = {
        {0xc000, 0x2a, 16}, {0x17000000, 0x0020, 32},
        {0x9702000140ULL, 0, 40}, {0x070000, 0, 24}, {0x8001, 0, 16},
        {0xc000, 0x34, 16}, {0x17000000, 0, 32}
    };
    constexpr int baud = (CLOCK_MHZ * 1000000 + 57600) / 115200;
    int frame = 0, edges = 0, busyUntil = 0, start = -1, tag = 0;
    uint64_t command = 0, result = 0;
    bool selected = false, clock = false;
    unsigned byte = 0;
    for (int i = 0; i < 60000000; ++i) {
        int pos = edges - int(clock);
        bool miso = frame < 7 && pos < frames[frame].bits &&
                    ((frames[frame].rx >> (frames[frame].bits - pos - 1)) & 1);
        d.p_radio__miso.set(miso);
        d.p_radio__busy.set(i < busyUntil);
        d.p_radio__dio1.set(false);
        d.p_clk.set(false); d.p_rst.set(i < 4); d.step();
        d.p_clk.set(true); d.step(); d.step();
        if (i < 4) continue;
        ram.edge(d);
        bool cs = !d.p_radio__nss.get<bool>(), clk = d.p_radio__sck.get<bool>();
        if ((cs && i < busyUntil) || (clk && !cs)) throw std::runtime_error("SPI timing");
        if (clk && !clock) {
            command = command * 2 + d.p_radio__mosi.get<bool>();
            ++edges;
        }
        if (!cs && selected) {
            if (frame >= 7 || frames[frame].tx != command || frames[frame].bits != edges)
                throw std::runtime_error("SPI command mismatch");
            busyUntil = i + (frame == 4 ? CLOCK_MHZ * 5000 : 100);
            ++frame;
            command = edges = 0;
        }
        clock = clk; selected = cs;
        bool tx = d.p_uart__tx.get<bool>();
        if (start < 0 && !tx) start = i;
        int t = i - start - baud * 3 / 2;
        if (start < 0 || t < 0 || t % baud) continue;
        if (t / baud < 8) byte |= unsigned(tx) << (t / baud);
        else {
            if (!tx || frame != 7) throw std::runtime_error("early or malformed UART");
            int index = byte >> 4;
            if (index == tag + 1) {
                result = result * 16 + (byte & 15);
                if (++tag == 12) {
                    if (result != 0x2a0020340000ULL) throw std::runtime_error("incorrect report");
                    std::puts("PASS TCXO SPI sequence and UART 2a0020 340000");
                    return 0;
                }
            } else if (index != tag) throw std::runtime_error("UART tag");
            start = -1;
            byte = 0;
        }
    }
    throw std::runtime_error("TCXO simulation timeout");
}

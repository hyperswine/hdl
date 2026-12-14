#include "system.cc"
#include "sdram_model.h"
#include <cstdint>
#include <cstdio>
#include <stdexcept>

int main() {
    cxxrtl_design::p_system d;
    Sdram ram;
    struct Frame { unsigned __int128 tx, rx; int bits; };
    const Frame frames[] = {
        {0x9702000140,0,40}, {0x070000,0,24}, {0x897f,0,16},
        {0x9d01,0,16}, {0x8a01,0,16}, {0x98e1e9,0,24},
        {0x8639900000,0,40}, {0x9504070001,0,40}, {0x8ef704,0,24},
        {0x8b07040100,0,40}, {0x8c000c00080100,0,56}, {0x8f0000,0,24},
        {(static_cast<unsigned __int128>(0x080201)<<48),0,72},
        {(static_cast<unsigned __int128>(0x0e00)<<64)|0x54414e4732304b21ULL,0,80},
        {0x17000000,0,32}, {0x02ffff,0,24}, {0x83004000,0,32},
        {0x12000000,0,32}, {0x12000000,1,32}, {0x17000000,0,32}
    };
    constexpr int count = sizeof(frames)/sizeof(frames[0]);
    constexpr int baud = (CLOCK_MHZ * 1000000 + 57600) / 115200;
    int frame = 0, edges = 0, busyUntil = 0, start = -1;
    unsigned __int128 command = 0;
    bool selected = false, clock = false;
    unsigned byte = 0;
    for (int i = 0; i < 60000000; ++i) {
        int pos = edges - int(clock);
        bool miso = frame < count && pos < frames[frame].bits &&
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
            if (frame >= count || frames[frame].tx != command || frames[frame].bits != edges)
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
            if (!tx || frame != count || byte != 1) throw std::runtime_error("early or malformed UART");
            std::puts("PASS LoRa SPI commands, payload, IRQ polling and UART");
            return 0;
        }
    }
    throw std::runtime_error("LoRa simulation timeout");
}
